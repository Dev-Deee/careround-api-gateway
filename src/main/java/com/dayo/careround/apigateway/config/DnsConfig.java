package com.dayo.careround.apigateway.config;

import java.time.Duration;
import org.springframework.cloud.gateway.config.HttpClientCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class DnsConfig {

    /** The address of a service is looked up again after a few seconds, whatever the DNS server allows. */
    @Bean
    public HttpClientCustomizer shortDnsCache(RoutesProperties routes) {
        if (routes.getDnsCacheSeconds() < 1) {
            throw new IllegalArgumentException("app.routes.dns-cache-seconds: at least 1");
        }
        Duration max = Duration.ofSeconds(routes.getDnsCacheSeconds());
        return client -> client.resolver(spec -> spec.cacheMaxTimeToLive(max));
    }
}
