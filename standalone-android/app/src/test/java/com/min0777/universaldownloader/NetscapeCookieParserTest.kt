// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import com.min0777.universaldownloader.download.NetscapeCookieParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NetscapeCookieParserTest {

    private val fixedNow = 1_700_000_000L

    @Test
    fun testStandardNetscapeRowsAndSessionCookie() {
        val content = """
            # Netscape HTTP Cookie File
            # https://curl.se/docs/http-cookies.html

            .bilibili.com	TRUE	/	TRUE	1800000000	SESSDATA	abc123%2Cxyz
            example.com	FALSE	/app	FALSE	0	session_id	tok=999
        """.trimIndent()

        val cookies = NetscapeCookieParser.parseNetscapeCookies(content, nowEpochSeconds = fixedNow)
        assertEquals(2, cookies.size)

        val first = cookies[0]
        assertEquals(".bilibili.com", first.domain)
        assertTrue(first.includeSubdomains)
        assertEquals("/", first.path)
        assertTrue(first.secure)
        assertFalse(first.httpOnly)
        assertEquals("SESSDATA", first.name)
        assertEquals("abc123%2Cxyz", first.value)
        assertEquals("https://bilibili.com/", first.targetUrl)
        assertTrue(first.setCookieHeader.startsWith("SESSDATA=abc123%2Cxyz; Domain=.bilibili.com; Path=/"))
        assertTrue(first.setCookieHeader.contains("; Secure"))
        assertTrue(first.setCookieHeader.contains("; Expires="))
        assertFalse(first.setCookieHeader.contains("; HttpOnly"))

        val second = cookies[1]
        assertEquals("example.com", second.domain)
        assertFalse(second.includeSubdomains)
        assertEquals("/app", second.path)
        assertFalse(second.secure)
        assertEquals(0L, second.expiresEpochSeconds)
        assertEquals("http://example.com/app", second.targetUrl)
        assertFalse(second.setCookieHeader.contains("; Secure"))
        assertFalse(second.setCookieHeader.contains("; Expires="))
    }

    @Test
    fun testHttpOnlyPrefixParsedCorrectly() {
        val content = "#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t1800000000\tHSID\tsecretVal"
        val cookies = NetscapeCookieParser.parseNetscapeCookies(content, nowEpochSeconds = fixedNow)

        assertEquals(1, cookies.size)
        val c = cookies[0]
        assertTrue(c.httpOnly)
        assertEquals(".youtube.com", c.domain)
        assertEquals("https://youtube.com/", c.targetUrl)
        assertTrue(c.setCookieHeader.contains("; HttpOnly"))
        assertTrue(c.setCookieHeader.contains("; Secure"))
    }

    @Test
    fun testSkipsCommentsBlankLinesAndExpiredEntries() {
        val content = """
            # Comment line
               # Indented comment

            .expired.com	TRUE	/	TRUE	1699999999	old_tok	dead
            .exact.com	TRUE	/	TRUE	1700000000	exact_tok	dead
            .valid.com	TRUE	/	TRUE	1700000001	fresh_tok	alive
            .session.com	TRUE	/	FALSE	0	sess_tok	alive_sess
        """.trimIndent()

        val cookies = NetscapeCookieParser.parseNetscapeCookies(content, nowEpochSeconds = fixedNow)
        assertEquals(2, cookies.size)
        assertEquals(listOf("fresh_tok", "sess_tok"), cookies.map { it.name })
    }

    @Test
    fun testToleratesMalformedRows() {
        val content = """
            not_enough_columns	TRUE	/
            .bad-expiry.com	TRUE	/	TRUE	notanumber	k	v
            	TRUE	/	TRUE	1800000000	empty_domain	v
            .empty-name.com	TRUE	/	TRUE	1800000000		v
            .ok.com	TRUE	/	FALSE	1800000000	good_name	
        """.trimIndent()

        val cookies = NetscapeCookieParser.parseNetscapeCookies(content, nowEpochSeconds = fixedNow)
        assertEquals(1, cookies.size)
        assertEquals("good_name", cookies[0].name)
        assertEquals("", cookies[0].value)
    }
}
