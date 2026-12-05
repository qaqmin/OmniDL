// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SignatureMarkTest {
    @Test
    fun testProvenanceMarkVerifies() {
        assertEquals("qaqmin", SignatureMark.AUTHOR)
        assertEquals("https://github.com/qaqmin/OmniDL", SignatureMark.REPO_URL)
        assertEquals("qaqmin|https://github.com/qaqmin/OmniDL", SignatureMark.mark())
        assertTrue(SignatureMark.verify())
    }
}
