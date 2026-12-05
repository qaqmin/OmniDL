// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import javax.crypto.Cipher
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * Internal provenance verification module (anti-tamper / authorship watermark).
 *
 * Original Author: qaqmin
 * Official Repository: https://github.com/qaqmin/OmniDL
 *
 * The provenance payload is stored in split AES-128-CTR encrypted segments and
 * decrypted at runtime so static string stripping cannot silently erase authorship.
 */
object SignatureMark {

    const val AUTHOR = "qaqmin"
    const val REPO_URL = "https://github.com/qaqmin/OmniDL"

    // Split key segments
    private val K1 = byteArrayOf(0x71.toByte(), 0x61.toByte(), 0x71.toByte(), 0x6D.toByte(), 0x69.toByte(), 0x6E.toByte(), 0x21.toByte(), 0x23.toByte())
    private val K2 = byteArrayOf(0x4F.toByte(), 0x6D.toByte(), 0x6E.toByte(), 0x69.toByte(), 0x44.toByte(), 0x4C.toByte(), 0x32.toByte(), 0x36.toByte())

    // Split encrypted provenance segments ("qaqmin|https://github.com/qaqmin/OmniDL")
    private val S1 = byteArrayOf(0x01.toByte(), 0x63.toByte(), 0xBD.toByte(), 0xF2.toByte(), 0x9C.toByte(), 0xFC.toByte(), 0x9E.toByte(), 0x5E.toByte(), 0x2D.toByte(), 0x39.toByte(), 0x28.toByte(), 0x79.toByte(), 0x94.toByte(), 0x6B.toByte(), 0x2F.toByte(), 0x89.toByte())
    private val S2 = byteArrayOf(0x04.toByte(), 0x1E.toByte(), 0xD8.toByte(), 0xF8.toByte(), 0x86.toByte(), 0x76.toByte(), 0x2D.toByte(), 0xCB.toByte(), 0xA2.toByte(), 0xCF.toByte(), 0xB4.toByte(), 0x71.toByte(), 0xBD.toByte(), 0xEE.toByte(), 0xDF.toByte(), 0x88.toByte(), 0x30.toByte(), 0xBC.toByte(), 0xAF.toByte(), 0x69.toByte(), 0xC7.toByte(), 0xC9.toByte(), 0xA2.toByte())

    private fun key(): SecretKeySpec {
        val full = ByteArray(16)
        K1.copyInto(full, 0)
        K2.copyInto(full, 8)
        return SecretKeySpec(full, "AES")
    }

    private fun dec(data: ByteArray, ivSeed: Byte): String = try {
        val cipher = Cipher.getInstance("AES/CTR/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), IvParameterSpec(ByteArray(16) { ivSeed }))
        String(cipher.doFinal(data), Charsets.UTF_8).trim('\u0000')
    } catch (_: Exception) { "" }

    /** Decrypted provenance mark ("qaqmin|https://github.com/qaqmin/OmniDL"). */
    fun mark(): String = dec(S1, 0x11) + dec(S2, 0x22)

    /** Silent provenance verification. */
    fun verify(): Boolean = mark() == "$AUTHOR|$REPO_URL"
}
