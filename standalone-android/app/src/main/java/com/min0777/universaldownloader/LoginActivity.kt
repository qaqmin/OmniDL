// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.annotation.SuppressLint
import android.os.Bundle
import android.view.View
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity

class LoginActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private lateinit var progressBar: ProgressBar
    private lateinit var tvTitle: TextView
    private lateinit var btnDone: View

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_login)

        val platform = intent.getStringExtra("platform") ?: "bilibili"
        // 恢复备份 cookie（App 数据被清时自动还原，防重复登录触发风控）
        val restored = restoreBackupCookie(this, platform)
        val loginUrl = getLoginUrl(platform)
        val title = getPlatformTitle(platform)

        webView = findViewById(R.id.webView)
        progressBar = findViewById(R.id.progressBar)
        tvTitle = findViewById(R.id.tvLoginTitle)
        btnDone = findViewById(R.id.btnLoginDone)

        tvTitle.text = title
        if (restored) {
            Toast.makeText(this, "Restored login session from backup; no need to sign in again", Toast.LENGTH_LONG).show()
        }

        setupWebView(platform)
        webView.loadUrl(loginUrl)

        btnDone.setOnClickListener {
            // 先导航到主域名确保 cookies 被 CookieManager 记录
            val mainUrl = getMainUrl(platform)
            if (mainUrl != loginUrl) {
                webView.loadUrl(mainUrl)
            }
            // 检查 cookies
            val cm = CookieManager.getInstance()
            cm.flush()
            val cookiesMain = cm.getCookie(mainUrl) ?: ""
            val cookiesLogin = cm.getCookie(loginUrl) ?: ""
            val cookie = if (cookiesMain.isNotEmpty()) cookiesMain else cookiesLogin
            val msg = if (cookiesMain.isNotEmpty()) {
                "Login successful! Cookies: ${cookiesMain.take(50)}..."
            } else if (cookiesLogin.isNotEmpty()) {
                "Login partially detected, please wait..."
            } else {
                "No login cookies detected; please make sure you are signed in"
            }
            // 备份 cookie 到公共外部存储（防 uninstall/清除数据丢失，重装后自动恢复）。
            // 注意：App 外部目录（getExternalFilesDir）会被 pm clear 连带清除——实测。
            // 必须放公共目录 /sdcard/cookie_backup/（pm clear 不清公共存储）。
            if (cookie.isNotEmpty()) {
                try {
                    val backupDir = java.io.File(
                        android.os.Environment.getExternalStoragePublicDirectory(android.os.Environment.DIRECTORY_DOWNLOADS),
                        "cookie_backup"
                    )
                    if (!backupDir.exists()) backupDir.mkdirs()
                    java.io.File(backupDir, "$platform.txt").writeText(cookie)
                } catch (_: Exception) {
                }
            }
            Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
            finish()
        }
    }

    companion object {
        /** 启动登录页前恢复备份 cookie（App 数据被清时自动还原，防重复登录触发风控） */
        fun restoreBackupCookie(@Suppress("UNUSED_PARAMETER") context: android.content.Context, platform: String): Boolean {
            return try {
                val f = java.io.File(
                    android.os.Environment.getExternalStoragePublicDirectory(android.os.Environment.DIRECTORY_DOWNLOADS),
                    "cookie_backup/$platform.txt"
                )
                if (!f.exists()) return false
                val cookie = f.readText()
                if (cookie.isBlank()) return false
                val mainUrl = when (platform) {
                    "instagram" -> "https://www.instagram.com/"
                    "youtube" -> "https://www.youtube.com/"
                    "bilibili" -> "https://www.bilibili.com/"
                    "xiaohongshu" -> "https://www.xiaohongshu.com/"
                    "douyin" -> "https://www.douyin.com/"
                    "yuanbao" -> "https://yuanbao.tencent.com/"
                    // 微博 cookie 存 .weibo.com 域（SUB/SUBP 等），备份还原必须回主域
                    "weibo" -> "https://weibo.com/"
                    else -> return false
                }
                CookieManager.getInstance().apply {
                    setAcceptCookie(true)
                    // 逐对 setCookie 到主域
                    cookie.split("; ").forEach { pair ->
                        val kv = pair.split("=", limit = 2)
                        if (kv.size == 2) {
                            setCookie(mainUrl, "${kv[0]}=${kv[1]}; Path=/; Domain=.${mainUrl.removePrefix("https://").trimEnd('/')}")
                        }
                    }
                    flush()
                }
                true
            } catch (_: Exception) {
                false
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView(platform: String) {
        CookieManager.getInstance().apply {
            setAcceptCookie(true)
            setAcceptThirdPartyCookies(webView, true)
        }

        webView.apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.userAgentString = getPlatformUA(platform)
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView, url: String) {
                    progressBar.visibility = View.GONE
                    // 抖音：桌面版首页无独立登录页，登录入口是右上角「登录」按钮
                    // 触发的弹窗组件。页面就绪后自动注入一次点击（幂等：仅未登录时）
                    if (platform == "douyin") {
                        view.evaluateJavascript(
                            """
                            (function(){
                                try {
                                    var els = document.querySelectorAll('button,a,div[role=button],span,div');
                                    var el = null;
                                    for (var i = 0; i < els.length; i++) {
                                        var t = (els[i].innerText || '').trim();
                                        if ((t === '登录' || t === '登陆') && els[i].offsetParent !== null) { el = els[i]; break; }
                                    }
                                    if (el) { el.click(); return 'clicked'; }
                                    return 'not-found';
                                } catch (e) { return 'err:' + e.message; }
                            })()
                            """.trimIndent(),
                            null
                        )
                    }
                    // 元宝：同抖音模式，桌面版主页右上角「登录」按钮弹出登录弹窗。
                    // 排除「安装电脑版」等含「登录」子串的按钮，精确匹配「登录」。
                    if (platform == "yuanbao") {
                        view.evaluateJavascript(
                            """
                            (function(){
                                try {
                                    var els = document.querySelectorAll('button,a,div[role=button],span,div');
                                    var el = null;
                                    for (var i = 0; i < els.length; i++) {
                                        var t = (els[i].innerText || '').trim();
                                        if (t === '登录' && els[i].offsetParent !== null) { el = els[i]; break; }
                                    }
                                    if (el) { el.click(); return 'clicked'; }
                                    return 'not-found';
                                } catch (e) { return 'err:' + e.message; }
                            })()
                            """.trimIndent(),
                            null
                        )
                    }
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onProgressChanged(view: WebView, newProgress: Int) {
                    progressBar.progress = newProgress
                }
            }
        }
    }

    private fun getLoginUrl(platform: String): String = when (platform) {
        "bilibili" -> "https://passport.bilibili.com/login"
        "xiaohongshu" -> "https://www.xiaohongshu.com/login"
        // douyin 无可用独立登录页（sso.douyin.com 移动端渲染为「下载APP/电脑版」
        // 推广轮播页、/login 302 到缺参报错接口，均实测确认），改加载桌面版
        // 首页，由 onPageFinished 注入 JS 自动点击右上角「登录」按钮弹出
        // 登录弹窗（二维码/手机号表单）
        "douyin" -> "https://www.douyin.com/?recommend=1"
        "weibo" -> "https://weibo.com/login.php"
        "kuaishou" -> "https://www.kuaishou.com"
        // 元宝：桌面版主页右上角「登录」按钮触发的登录弹窗（微信/手机/QQ 三种方式），
        // 桌面 UA 渲染正常、扫码二维码组件真实渲染（2026-09-19 桌面 Chrome 实测确认）。
        // 无独立登录域名可用，同抖音模式：加载主页 + onPageFinished 自动点「登录」。
        "yuanbao" -> "https://yuanbao.tencent.com"
        // YouTube：accounts.google.com 登录页（独立登录域名，无弹窗注入需求），
        // 登录后 cookie 存 .youtube.com 域（下载时 _yt_cookie_header 取）。
        // 登录成功后 Google 会 302 回 youtube.com 主页，getMainUrl 导航确保记录。
        "youtube" -> "https://accounts.google.com/ServiceLogin?continue=https%3A%2F%2Fwww.youtube.com%2F"
        // Instagram：独立登录域名（无弹窗注入需求）。登录后 cookie 记在
        // .instagram.com / www.instagram.com 域（下载时 _ig_cookie_header 取）。
        // getMainUrl 导航确保记录。
        "instagram" -> "https://www.instagram.com/accounts/login/"
        // Pixiv：独立登录页（PHPSESSID cookie）。含 reCAPTCHA（跨域 iframe，
        // setAcceptThirdPartyCookies 已开）；桌面 UA 渲染更完整。
        "pixiv" -> "https://accounts.pixiv.net/login.php"
        else -> "https://www.bilibili.com"
    }

    private fun getMainUrl(platform: String): String = when (platform) {
        "xiaohongshu" -> "https://www.xiaohongshu.com/"
        "bilibili" -> "https://www.bilibili.com/"
        "douyin" -> "https://www.douyin.com/"
        // 元宝 cookie 存 .tencent.com 域（hy_user/hy_token），主域导航确保记录
        "yuanbao" -> "https://yuanbao.tencent.com/"
        // YouTube cookie 存 .youtube.com 域（SID/SAPISID 等），主域导航确保记录
        "youtube" -> "https://www.youtube.com/"
        // Instagram cookie 域（sessionid/ds_user_id 等），主域导航确保记录
        "instagram" -> "https://www.instagram.com/"
        // Pixiv cookie 存 .pixiv.net 域（PHPSESSID），主域导航确保记录
        "pixiv" -> "https://www.pixiv.net/"
        // 微博 cookie 存 .weibo.com 域（SUB/SUBP 等），登录完成 302 回主域时导航
        // 确保 CookieManager 记录完整（既有缺口：此前落到 else 分支 = bilibili，
        // 导致 .weibo.com 域 cookie 落库不完整）
        "weibo" -> "https://weibo.com/"
        else -> "https://www.bilibili.com/"
    }

    private fun getPlatformUA(platform: String): String = when (platform) {
        // 小红书/抖音/元宝用桌面UA：移动UA会被跳转App推广页/下载引导页
        // YouTube 也用桌面UA：移动UA会被引导「打开应用」
        // Instagram 也用桌面UA：移动UA会被跳转 App 推广页/引导下载
        // Pixiv 也用桌面UA：登录页 reCAPTCHA 桌面渲染更完整
        // 微博也用桌面UA：login.php 桌面版含扫码/账号密码完整形态
        // （实测两种 UA 均 302 至 passport.weibo.com/visitor 访客引导，WebView 内自动通过）
        "xiaohongshu", "douyin", "yuanbao", "youtube", "instagram", "pixiv", "weibo" ->
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
        else -> "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"
    }

    private fun getPlatformTitle(platform: String): String = when (platform) {
        "bilibili" -> "Sign in to Bilibili"
        "xiaohongshu" -> "Sign in to Xiaohongshu"
        "douyin" -> "Sign in to Douyin"
        "weibo" -> "Sign in to Weibo"
        "kuaishou" -> "Sign in to Kuaishou"
        "yuanbao" -> "Sign in to Tencent Yuanbao (required for WeChat Channels)"
        "youtube" -> "Sign in to YouTube (optional, unlocks member quality)"
        "instagram" -> "Sign in to Instagram (optional, for login-gated posts)"
        "pixiv" -> "Sign in to Pixiv (optional, for login-gated works)"
        else -> "Platform Login"
    }

    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        if (webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }
}
