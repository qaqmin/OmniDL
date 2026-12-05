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
        assertTrue(AboutBox.isNewer("ai.1.0.47", "ai.1.0.46"))
        assertTrue(AboutBox.isNewer("v1.1.0", "ai.1.0.47"))
        assertFalse(AboutBox.isNewer("ai.1.0.47", "ai.1.0.47"))
        assertFalse(AboutBox.isNewer("ai.1.0.45", "ai.1.0.46"))
    }
}
