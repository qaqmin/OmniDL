// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader.download

import android.webkit.CookieManager
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/**
 * Pure-JVM parser for Netscape HTTP Cookie File (`cookies.txt`) format
 * plus a WebView CookieManager injector.
 */
object NetscapeCookieParser {

    private const val HTTP_ONLY_PREFIX = "#HttpOnly_"

    data class ParsedCookie(
        val domain: String,
        val includeSubdomains: Boolean,
        val path: String,
        val secure: Boolean,
        val expiresEpochSeconds: Long,
        val name: String,
        val value: String,
        val httpOnly: Boolean,
        val targetUrl: String,
        val setCookieHeader: String,
    )

    /**
     * Parse standard 7-column tab-separated Netscape cookies.txt content.
     * - Skips blank lines and `#` comments
     * - Supports `#HttpOnly_` prefixed lines
     * - Filters expired entries (keeps session cookies with expiry == 0)
     * - Silently ignores malformed rows
     */
    fun parseNetscapeCookies(
        content: String,
        nowEpochSeconds: Long = System.currentTimeMillis() / 1000L,
    ): List<ParsedCookie> {
        if (content.isBlank()) return emptyList()
        val results = mutableListOf<ParsedCookie>()

        for (rawLine in content.lineSequence()) {
            val line = rawLine.trimEnd('\r')
            if (line.isBlank()) continue

            val httpOnly: Boolean
            val dataLine: String
            val trimmedStart = line.trimStart()
            if (trimmedStart.startsWith(HTTP_ONLY_PREFIX, ignoreCase = true)) {
                httpOnly = true
                dataLine = trimmedStart.substring(HTTP_ONLY_PREFIX.length)
            } else if (trimmedStart.startsWith("#")) {
                continue
            } else {
                httpOnly = false
                dataLine = line
            }

            val parts = dataLine.split('\t')
            if (parts.size < 7) continue

            val domain = parts[0].trim()
            val cleanHost = domain.trimStart('.')
            if (cleanHost.isEmpty() || cleanHost.any { it.isWhitespace() }) continue

            val includeSubdomains = parts[1].trim().equals("TRUE", ignoreCase = true)
            val rawPath = parts[2].trim()
            val path = when {
                rawPath.isEmpty() -> "/"
                rawPath.startsWith("/") -> rawPath
                else -> "/$rawPath"
            }
            val secure = parts[3].trim().equals("TRUE", ignoreCase = true)
            val expires = parts[4].trim().toLongOrNull() ?: continue
            if (expires > 0L && expires <= nowEpochSeconds) continue

            val name = parts[5].trim()
            if (name.isEmpty()) continue
            val value = if (parts.size == 7) parts[6] else parts.drop(6).joinToString("\t")

            val scheme = if (secure) "https" else "http"
            val targetUrl = "$scheme://$cleanHost$path"

            val header = buildString {
                append(name).append('=').append(value)
                append("; Domain=").append(domain)
                append("; Path=").append(path)
                if (expires > 0L) {
                    append("; Expires=").append(formatHttpDate(expires))
                }
                if (secure) append("; Secure")
                if (httpOnly) append("; HttpOnly")
            }

            results.add(
                ParsedCookie(
                    domain = domain,
                    includeSubdomains = includeSubdomains,
                    path = path,
                    secure = secure,
                    expiresEpochSeconds = expires,
                    name = name,
                    value = value,
                    httpOnly = httpOnly,
                    targetUrl = targetUrl,
                    setCookieHeader = header,
                )
            )
        }
        return results
    }

    /**
     * Inject parsed cookies into Android WebView's CookieManager and flush to disk.
     * Returns the number of cookies injected.
     */
    fun injectIntoWebView(cookies: List<ParsedCookie>): Int {
        if (cookies.isEmpty()) return 0
        val cm = CookieManager.getInstance()
        cm.setAcceptCookie(true)
        var count = 0
        for (cookie in cookies) {
            cm.setCookie(cookie.targetUrl, cookie.setCookieHeader)
            count++
        }
        cm.flush()
        return count
    }

    private fun formatHttpDate(epochSeconds: Long): String =
        DateTimeFormatter.RFC_1123_DATE_TIME.format(
            Instant.ofEpochSecond(epochSeconds).atOffset(ZoneOffset.UTC)
        )
}
