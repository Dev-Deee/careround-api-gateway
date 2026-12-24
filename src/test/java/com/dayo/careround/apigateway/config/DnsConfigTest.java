package com.dayo.careround.apigateway.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.sun.net.httpserver.HttpServer;
import io.netty.bootstrap.Bootstrap;
import io.netty.buffer.Unpooled;
import io.netty.channel.Channel;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelInitializer;
import io.netty.channel.MultiThreadIoEventLoopGroup;
import io.netty.channel.SimpleChannelInboundHandler;
import io.netty.channel.nio.NioIoHandler;
import io.netty.channel.socket.nio.NioDatagramChannel;
import io.netty.handler.codec.dns.DatagramDnsQuery;
import io.netty.handler.codec.dns.DatagramDnsQueryDecoder;
import io.netty.handler.codec.dns.DatagramDnsResponse;
import io.netty.handler.codec.dns.DatagramDnsResponseEncoder;
import io.netty.handler.codec.dns.DefaultDnsQuestion;
import io.netty.handler.codec.dns.DefaultDnsRawRecord;
import io.netty.handler.codec.dns.DnsRecordType;
import io.netty.handler.codec.dns.DnsSection;
import io.netty.resolver.ResolvedAddressTypes;
import io.netty.resolver.dns.DnsAddressResolverGroup;
import io.netty.resolver.dns.SingletonDnsServerAddressStreamProvider;
import java.net.InetSocketAddress;
import java.time.Duration;
import org.junit.jupiter.api.Test;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.boot.test.context.runner.ReactiveWebApplicationContextRunner;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import reactor.netty.http.client.HttpClient;

class DnsConfigTest {

    /** A name server that allows 600 seconds, as Docker's does. The service moves from 127.0.0.2 to 127.0.0.3. */
    @Test
    void aServiceThatMovedIsFoundAgain() throws Exception {
        byte[] address = {127, 0, 0, 2};
        MultiThreadIoEventLoopGroup group = new MultiThreadIoEventLoopGroup(1, NioIoHandler.newFactory());
        HttpServer service = null;
        try {
            Channel dns = new Bootstrap().group(group).channel(NioDatagramChannel.class).handler(new ChannelInitializer<>() {
                @Override
                protected void initChannel(Channel ch) {
                    ch.pipeline().addLast(new DatagramDnsQueryDecoder(), new DatagramDnsResponseEncoder(),
                            new SimpleChannelInboundHandler<DatagramDnsQuery>() {
                                @Override
                                protected void channelRead0(ChannelHandlerContext ctx, DatagramDnsQuery query) {
                                    DefaultDnsQuestion question = query.recordAt(DnsSection.QUESTION);
                                    DatagramDnsResponse answer = new DatagramDnsResponse(query.recipient(), query.sender(), query.id());
                                    answer.addRecord(DnsSection.QUESTION, question);
                                    answer.addRecord(DnsSection.ANSWER, new DefaultDnsRawRecord(
                                            question.name(), DnsRecordType.A, 600, Unpooled.copiedBuffer(address)));
                                    ctx.writeAndFlush(answer);
                                }
                            });
                }
            }).bind("127.0.0.1", 0).sync().channel();
            InetSocketAddress nameServer = (InetSocketAddress) dns.localAddress();

            RoutesProperties routes = new RoutesProperties();
            routes.setDnsCacheSeconds(1);
            HttpClient client = new DnsConfig().shortDnsCache(routes).customize(HttpClient.newConnection());
            HttpClient viaTestServer = client.resolver(spec -> {
                spec.cacheMaxTimeToLive(client.configuration().getNameResolverProvider().cacheMaxTimeToLive());
                spec.dnsAddressResolverGroupProvider(builder -> new DnsAddressResolverGroup(builder
                        .nameServerProvider(new SingletonDnsServerAddressStreamProvider(nameServer))
                        .resolvedAddressTypes(ResolvedAddressTypes.IPV4_ONLY)));
            });

            service = serve("127.0.0.2", 0);
            int port = service.getAddress().getPort();
            assertThat(status(viaTestServer, port)).isEqualTo(204);

            service.stop(0);
            address[3] = 3;
            service = serve("127.0.0.3", port);
            Thread.sleep(1500);
            assertThat(status(viaTestServer, port)).isEqualTo(204);
        } finally {
            if (service != null) service.stop(0);
            group.shutdownGracefully(0, 1, java.util.concurrent.TimeUnit.SECONDS);
        }
    }

    @Test
    void theDefaultIsAFewSeconds() {
        HttpClient client = new DnsConfig().shortDnsCache(new RoutesProperties()).customize(HttpClient.create());
        assertThat(client.configuration().getNameResolverProvider().cacheMaxTimeToLive()).isEqualTo(Duration.ofSeconds(5));
    }

    @Test
    void zeroIsRefusedWithTheNameOfTheSetting() {
        RoutesProperties routes = new RoutesProperties();
        routes.setDnsCacheSeconds(0);
        assertThatThrownBy(() -> new DnsConfig().shortDnsCache(routes)).hasMessageContaining("app.routes.dns-cache-seconds");
    }

    /** The client the gateway really uses, as Spring builds it. */
    @Test
    void springAppliesItToTheGatewaysClient() {
        new ReactiveWebApplicationContextRunner().withUserConfiguration(App.class)
                .run(context -> assertThat(context.getBean(HttpClient.class).configuration().getNameResolverProvider()
                        .cacheMaxTimeToLive()).isEqualTo(Duration.ofSeconds(5)));
    }

    @Configuration
    @EnableAutoConfiguration
    @Import({DnsConfig.class, RoutesProperties.class})
    static class App {
    }

    private static HttpServer serve(String host, int port) throws Exception {
        HttpServer server = HttpServer.create(new InetSocketAddress(host, port), 0);
        server.createContext("/", exchange -> { exchange.sendResponseHeaders(204, -1); exchange.close(); });
        server.start();
        return server;
    }

    private static int status(HttpClient client, int port) {
        return client.get().uri("http://moving-service.test:" + port + "/")
                .responseSingle((r, body) -> reactor.core.publisher.Mono.just(r.status().code())).block(Duration.ofSeconds(5));
    }
}
