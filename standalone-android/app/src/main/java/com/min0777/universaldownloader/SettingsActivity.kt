// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.net.Uri
import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.View
import android.widget.AdapterView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.min0777.universaldownloader.databinding.ActivitySettingsBinding
import com.min0777.universaldownloader.download.AppPreferences
import com.min0777.universaldownloader.download.NetscapeCookieParser
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Dedicated Settings screen for download defaults, proxy, Netscape cookies.txt import,
 * and maintenance tools.
 */
class SettingsActivity : AppCompatActivity() {

    private lateinit var binding: ActivitySettingsBinding

    private val cookiePickerLauncher =
        registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
            if (uri != null) {
                importCookiesFromUri(uri)
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivitySettingsBinding.inflate(layoutInflater)
        setContentView(binding.root)

        binding.btnBack.setOnClickListener { finish() }

        initDownloadDefaults()
        initNetworkAndCookies()
        initTools()
    }

    private fun initDownloadDefaults() {
        binding.swAudioOnly.isChecked = AppPreferences.isAudioOnly(this)
        binding.swAudioOnly.setOnCheckedChangeListener { _, isChecked ->
            AppPreferences.setAudioOnly(this, isChecked)
        }

        binding.swWifiOnly.isChecked = AppPreferences.isWifiOnly(this)
        binding.swWifiOnly.setOnCheckedChangeListener { _, isChecked ->
            AppPreferences.setWifiOnly(this, isChecked)
        }

        val initialPos = heightToPosition(AppPreferences.getMaxHeight(this))
        binding.spDefaultQuality.setSelection(initialPos, false)
        binding.spDefaultQuality.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                AppPreferences.setMaxHeight(this@SettingsActivity, positionToHeight(position))
            }

            override fun onNothingSelected(parent: AdapterView<*>?) = Unit
        }

        val currentSubdir = AppPreferences.getCustomSubdir(this)
        binding.etCustomSubdir.setText(currentSubdir)
        updateSubdirPreview(currentSubdir)

        binding.etCustomSubdir.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable?) {
                val sanitized = AppPreferences.sanitizeSubdir(s?.toString() ?: "")
                AppPreferences.setCustomSubdir(this@SettingsActivity, sanitized)
                updateSubdirPreview(sanitized)
            }
        })
    }

    private fun updateSubdirPreview(sanitized: String) {
        val path = if (sanitized.isEmpty()) "Downloads/" else "Downloads/$sanitized/"
        binding.tvSubdirPreview.text = getString(R.string.settings_subdir_preview, path)
    }

    private fun initNetworkAndCookies() {
        binding.etProxyUrl.setText(AppPreferences.getProxyUrl(this))

        binding.btnSaveProxy.setOnClickListener {
            val proxy = binding.etProxyUrl.text.toString().trim()
            AppPreferences.setProxyUrl(this, proxy)
            lifecycleScope.launch(Dispatchers.IO) {
                val applied = PythonBridge.applyProxy(proxy)
                withContext(Dispatchers.Main) {
                    val msg = if (applied.isNotEmpty()) {
                        getString(R.string.settings_proxy_saved, applied)
                    } else {
                        getString(R.string.settings_proxy_cleared)
                    }
                    Toast.makeText(this@SettingsActivity, msg, Toast.LENGTH_SHORT).show()
                }
            }
        }

        binding.btnClearProxy.setOnClickListener {
            binding.etProxyUrl.setText("")
            AppPreferences.setProxyUrl(this, "")
            lifecycleScope.launch(Dispatchers.IO) {
                PythonBridge.applyProxy("")
                withContext(Dispatchers.Main) {
                    Toast.makeText(
                        this@SettingsActivity,
                        getString(R.string.settings_proxy_cleared),
                        Toast.LENGTH_SHORT
                    ).show()
                }
            }
        }

        binding.btnImportCookies.setOnClickListener {
            cookiePickerLauncher.launch(arrayOf("text/plain", "text/*", "application/octet-stream"))
        }
    }

    private fun importCookiesFromUri(uri: Uri) {
        lifecycleScope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val text = contentResolver.openInputStream(uri)?.bufferedReader()?.use { it.readText() }
                        ?: ""
                    NetscapeCookieParser.parseNetscapeCookies(text)
                }
            }
            result.onSuccess { parsed ->
                if (parsed.isEmpty()) {
                    Toast.makeText(
                        this@SettingsActivity,
                        getString(R.string.settings_cookies_empty),
                        Toast.LENGTH_LONG
                    ).show()
                } else {
                    val count = NetscapeCookieParser.injectIntoWebView(parsed)
                    Toast.makeText(
                        this@SettingsActivity,
                        getString(R.string.settings_cookies_imported, count),
                        Toast.LENGTH_LONG
                    ).show()
                }
            }.onFailure { err ->
                Toast.makeText(
                    this@SettingsActivity,
                    getString(R.string.settings_cookies_failed, err.message ?: "unknown error"),
                    Toast.LENGTH_LONG
                ).show()
            }
        }
    }

    private fun initTools() {
        binding.btnUpdateYtdlp.setOnClickListener {
            AboutBox.runYtdlpUpdate(this)
        }
        binding.btnClearCache.setOnClickListener {
            AboutBox.clearAppCache(this)
        }
        binding.btnOpenAbout.setOnClickListener {
            AboutBox.show(this)
        }
    }

    private fun positionToHeight(position: Int): Int = when (position) {
        1 -> 1080
        2 -> 720
        3 -> 480
        else -> 0
    }

    private fun heightToPosition(height: Int): Int = when (height) {
        1080 -> 1
        720 -> 2
        480 -> 3
        else -> 0
    }
}
