package com.dayo.careround.apigateway.config;

import lombok.Getter;
import lombok.Setter;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

@Getter
@Setter
@Component
@ConfigurationProperties(prefix = "app.rate-limit")
public class RateLimitProperties {

    private boolean enabled = true;
    private int loginPerMinute = 10;
    // A whole ward often shares one IP (NAT) and every tablet refreshes every 15 minutes, so refresh gets more room.
    private int refreshPerMinute = 30;
    // Every tablet of a ward may be unlocked at once in an emergency. auth-service also counts wrong passwords per person.
    private int unlockPerMinute = 120;
    private int activatePerMinute = 10;
    private int redisTimeoutMs = 500;

    public record Bucket(String name, int limit) {}

    // Only these paths are limited (the JWKS endpoint on the same route is not).
    public Bucket bucketFor(String path) {
        return switch (path) {
            case "/api/v1/auth/login" -> new Bucket("login", loginPerMinute);
            case "/api/v1/auth/refresh" -> new Bucket("refresh", refreshPerMinute);
            case "/api/v1/auth/unlock" -> new Bucket("unlock", unlockPerMinute);
            case "/api/v1/auth/activate-account" -> new Bucket("activate-account", activatePerMinute);
            // Token-in-link like activation, so it gets the same limit.
            case "/api/v1/auth/confirm-email-change" -> new Bucket("confirm-email-change", activatePerMinute);
            default -> null;
        };
    }
}
