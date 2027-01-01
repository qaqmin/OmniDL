// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader.download

import android.content.Context
import android.content.SharedPreferences

/**
 * Centralized SharedPreferences wrapper for OmniDL preferences.
 * Preserves backward compatibility with legacy proxy keys across "omnidl_prefs" and "settings".
 */
object AppPreferences {
    const val PREFS_NAME = "omnidl_prefs"
    private const val LEGACY_SETTINGS_PREFS = "settings"

    const val KEY_AUDIO_ONLY = "audio_only"
    const val KEY_MAX_HEIGHT = "max_height"
    const val KEY_PROXY_URL = "custom_proxy"
    private const val LEGACY_KEY_PROXY_URL = "proxy_url"
    const val KEY_WIFI_ONLY = "wifi_only"
    const val KEY_CUSTOM_SUBDIR = "custom_subdir"

    private fun prefs(context: Context): SharedPreferences =
        context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun isAudioOnly(context: Context): Boolean =
        prefs(context).getBoolean(KEY_AUDIO_ONLY, false)

    fun setAudioOnly(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_AUDIO_ONLY, enabled).apply()
    }

    fun getMaxHeight(context: Context): Int =
        prefs(context).getInt(KEY_MAX_HEIGHT, 0).coerceAtLeast(0)

    fun setMaxHeight(context: Context, height: Int) {
        prefs(context).edit().putInt(KEY_MAX_HEIGHT, height.coerceAtLeast(0)).apply()
    }

    fun getProxyUrl(context: Context): String {
        val p = prefs(context)
        if (p.contains(KEY_PROXY_URL)) {
            return p.getString(KEY_PROXY_URL, "")?.trim() ?: ""
        }
        val alt = p.getString(LEGACY_KEY_PROXY_URL, null)?.trim()
        if (!alt.isNullOrEmpty()) return alt

        val legacy = context.applicationContext
            .getSharedPreferences(LEGACY_SETTINGS_PREFS, Context.MODE_PRIVATE)
        val legacyPrimary = legacy.getString(KEY_PROXY_URL, null)?.trim()
        if (!legacyPrimary.isNullOrEmpty()) return legacyPrimary
        return legacy.getString(LEGACY_KEY_PROXY_URL, "")?.trim() ?: ""
    }

    fun setProxyUrl(context: Context, url: String) {
        val cleaned = url.trim()
        prefs(context).edit()
            .putString(KEY_PROXY_URL, cleaned)
            .putString(LEGACY_KEY_PROXY_URL, cleaned)
            .apply()
        context.applicationContext
            .getSharedPreferences(LEGACY_SETTINGS_PREFS, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_PROXY_URL, cleaned)
            .putString(LEGACY_KEY_PROXY_URL, cleaned)
            .apply()
    }

    fun isWifiOnly(context: Context): Boolean =
        prefs(context).getBoolean(KEY_WIFI_ONLY, false)

    fun setWifiOnly(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_WIFI_ONLY, enabled).apply()
    }

    fun getCustomSubdir(context: Context): String =
        sanitizeSubdir(prefs(context).getString(KEY_CUSTOM_SUBDIR, "") ?: "")

    fun setCustomSubdir(context: Context, subdir: String) {
        prefs(context).edit().putString(KEY_CUSTOM_SUBDIR, sanitizeSubdir(subdir)).apply()
    }

    /**
     * Pure-JVM sanitizer for a subdirectory name under Downloads/.
     * Strips path traversal (".."), slashes ('/', '\'), and illegal filename characters.
     */
    fun sanitizeSubdir(raw: String): String {
        val cleaned = raw.trim()
            .replace("..", "")
            .replace("/", "")
            .replace("\\", "")
            .replace(Regex("""[:*?"<>|\u0000-\u001F]"""), "")
            .trim('.')
            .trim()
        return cleaned.take(64)
    }
}
