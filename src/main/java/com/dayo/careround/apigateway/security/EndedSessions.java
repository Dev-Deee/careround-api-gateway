package com.dayo.careround.apigateway.security;

import io.jsonwebtoken.Claims;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Mono;

import java.time.Duration;

/**
 * Whether a valid token was ended early: the account was switched off, or the person chose a new password. auth-service writes
 * careround:session-end:{userId}: "off" refuses every token, a number those issued before that second. Without Redis the token
 * is accepted until it expires (15 minutes at most), so that a Redis outage locks nobody out.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class EndedSessions {

    private static final String KEY = "careround:session-end:";

    private final ReactiveStringRedisTemplate redis;

    @Value("${app.session-end.redis-timeout-ms:300}")
    private long timeoutMs = 300;

    public Mono<Boolean> isEnded(Claims claims) {
        return redis.opsForValue().get(KEY + claims.getSubject())
                .timeout(Duration.ofMillis(timeoutMs))
                .map(value -> ends(value, claims))
                .onErrorResume(e -> {
                    log.warn("Could not check for ended sessions: {}", e.toString());
                    return Mono.just(false);
                })
                .defaultIfEmpty(false);
    }

    private static boolean ends(String value, Claims claims) {
        if (value.equals("off")) return true;
        try {
            return claims.getIssuedAt() == null || claims.getIssuedAt().toInstant().getEpochSecond() < Long.parseLong(value);
        } catch (NumberFormatException e) {
            return false;
        }
    }
}
