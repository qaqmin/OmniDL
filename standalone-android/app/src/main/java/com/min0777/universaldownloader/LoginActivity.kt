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
        val loginUrl = getLoginUrl(platform)
        val title = getPlatformTitle(platform)

        webView = findViewById(R.id.webView)
        progressBar = findViewById(R.id.progressBar)
        tvTitle = findViewById(R.id.tvLoginTitle)
        btnDone = findViewById(R.id.btnLoginDone)

        tvTitle.text = title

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
            val msg = if (cookiesMain.isNotEmpty()) {
                "登录成功！Cookies: ${cookiesMain.take(50)}..."
            } else if (cookiesLogin.isNotEmpty()) {
                "登录部分成功，请稍候..."
            } else {
                "未检测到登录Cookies，请确认已登录"
            }
            Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
            finish()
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
        else -> "https://www.bilibili.com"
    }

    private fun getMainUrl(platform: String): String = when (platform) {
        "xiaohongshu" -> "https://www.xiaohongshu.com/"
        "bilibili" -> "https://www.bilibili.com/"
        "douyin" -> "https://www.douyin.com/"
        else -> "https://www.bilibili.com/"
    }

    private fun getPlatformUA(platform: String): String = when (platform) {
        // 小红书/抖音用桌面UA：移动UA会被跳转App推广页/下载引导页
        "xiaohongshu", "douyin" -> "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
        else -> "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"
    }

    private fun getPlatformTitle(platform: String): String = when (platform) {
        "bilibili" -> "登录 B站"
        "xiaohongshu" -> "登录 小红书"
        "douyin" -> "登录 抖音"
        "weibo" -> "登录 微博"
        "kuaishou" -> "登录 快手"
        else -> "平台登录"
    }

    override fun onBackPressed() {
        if (webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }
}
