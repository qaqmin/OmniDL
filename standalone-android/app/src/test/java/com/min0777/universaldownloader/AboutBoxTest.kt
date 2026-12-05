// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AboutBoxTest {
    @Test
    fun testRepoAndMirrorMetadata() {
        assertEquals("qaqmin", AboutBox.AUTHOR)
        assertEquals("https://github.com/qaqmin/OmniDL", AboutBox.REPO_URL)
        assertEquals("https://codeberg.org/min09577/OmniDL", AboutBox.MIRROR_URL)
    }

    @Test
    fun testSemanticVersionComparison() {
        assertTrue(AboutBox.isNewer("v2.0.0", "1.0.48"))
        assertTrue(AboutBox.isNewer("v2.0.0", "ai.1.0.48"))
        assertTrue(AboutBox.isNewer("v2.0.1", "2.0.0"))
        assertTrue(AboutBox.isNewer("v2.1.0", "2.0.9"))
        assertFalse(AboutBox.isNewer("v2.0.0", "2.0.0"))
        assertFalse(AboutBox.isNewer("v1.0.48", "2.0.0"))
    }
}
