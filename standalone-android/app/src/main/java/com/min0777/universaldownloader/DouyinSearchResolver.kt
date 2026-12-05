// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.annotation.SuppressLint
import android.os.Handler
import android.os.Looper
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import java.net.URLEncoder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

/**
 * 抖音「口令文本」搜索解析。
 *
 * 极速版分享口令（形如 "2.05 :4pm 09/09 j@P.Kj Ljc:/ 文案 #话题 ... 复制此链接，
 * 打开抖音极速版搜索"）没有短链也没有作品 ID，服务端又没有免签名解析接口，只能按
 * 文案搜索：主线程挂一个隐藏 WebView 打开 www.douyin.com/search/<关键词>，
 * 带上 CookieManager 里已有的抖音登录态，轮询 DOM 抓作品链接里的 aweme_id。
 *
 * 拿不到结果（未登录 / 验证码 / 无匹配）一律返回 null，由 Python 侧给出可读提示。
 * 与 DouyinWebViewResolver 同款线程模型：禁止主线程调用，内部投递主线程 + latch 等待。
 */
object DouyinSearchResolver {

    private const val TAG = "DySearch"
    private const val TIMEOUT_SECONDS = 30L

    private val mainHandler = Handler(Looper.getMainLooper())

    private val resultRef = AtomicReference<String?>(null)
    private val latchRef = AtomicReference<CountDownLatch?>(null)
    private val done = AtomicBoolean(false)
    private val destroyed = AtomicBoolean(false)

    @Volatile
    private var activeWebView: WebView? = null

    /** 作品 URL 里的 aweme_id：/video/7xxx、/note/7xxx、/slides/7xxx，或查询参数 modal_id/vid */
    private val AWEME_IN_TEXT = Regex("(?:video|note|slides)/([0-9]{15,25})")
    private val AWEME_IN_QUERY = Regex("(?:modal_id|aweme_id|vid)=([0-9]{15,25})")

    @JvmStatic
    fun search(keyword: String): String? {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            throw IllegalStateException("search() must not be called on main thread")
        }
        if (keyword.isBlank()) return null
        resultRef.set(null)
        done.set(false)
        destroyed.set(false)
        val latch = CountDownLatch(1)
        latchRef.set(latch)

        mainHandler.post {
            try {
                val wv = createWebView()
                activeWebView = wv
                val q = URLEncoder.encode(keyword, "UTF-8")
                attachAndLoad(wv, "https://www.douyin.com/search/$q?type=general")
            } catch (t: Throwable) {
                android.util.Log.w(TAG, "webview setup failed: ${t.message}")
                latch.countDown()
            }
        }

        val ok = latch.await(TIMEOUT_SECONDS, TimeUnit.SECONDS)
        val aid = resultRef.get()
        if (aid == null) {
            activeWebView?.let { wv -> mainHandler.post { snapshot(wv, "timeout") } }
        }
        android.util.Log.d(TAG, "search done=$ok aid=${aid?.take(22)}")
        return aid
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun createWebView(): WebView {
        val app = MyApp.instanceOrNull() ?: throw IllegalStateException("app not init")
        val wv = WebView(app)
        wv.layoutParams = android.view.ViewGroup.LayoutParams(0, 0)
        wv.alpha = 0f
        wv.visibility = android.view.View.INVISIBLE
        (MainActivity.foregroundActivity?.window?.decorView as? android.view.ViewGroup)
            ?.addView(wv)
        wv.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            userAgentString =
                "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 " +
                    "(KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"
            cacheMode = WebSettings.LOAD_DEFAULT
            mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
            blockNetworkImage = true
        }
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(wv, true)
        return wv
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun attachAndLoad(wv: WebView, url: String) {
        wv.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(
                view: WebView, request: WebResourceRequest
            ): WebResourceResponse? {
                val s = request.url.toString()
                if (!done.get()) {
                    // 搜索结果接口的请求 URL 不带 aweme_id，但页面跳转/内嵌链接会带；
                    // 这里只做低成本嗅探，主路径靠下面的 JS 轮询
                    AWEME_IN_QUERY.find(s)?.let { hit(it.groupValues[1]) }
                }
                return null
            }

            override fun onPageFinished(view: WebView, url: String?) {
                snapshot(view, "finished")
                probe(view)
            }
        }
        wv.loadUrl(url)
        var tries = 0
        val poll = object : Runnable {
            override fun run() {
                if (done.get() || destroyed.get() || tries++ > 14) return
                probe(wv)
                mainHandler.postDelayed(this, 2000)
            }
        }
        mainHandler.postDelayed(poll, 2500)
        // 首屏只召回少量结果：每 1.5s 滚一屏，边滚边探（滚 6 屏约覆盖 30 条）
        var scrolls = 0
        val scroll = object : Runnable {
            override fun run() {
                if (done.get() || destroyed.get() || scrolls++ > 6) return
                try {
                    wv.evaluateJavascript(
                        "window.scrollBy(0, Math.floor(window.innerHeight * 0.9));", null
                    )
                } catch (t: Throwable) {
                    android.util.Log.d(TAG, "scroll skipped: ${'$'}{t.message}")
                }
                probe(wv)
                mainHandler.postDelayed(this, 1500)
            }
        }
        mainHandler.postDelayed(scroll, 5000)
    }

    /** 从 DOM 里抓所有作品链接（SPA 渲染后 a[href] 才出现） */
    private fun probe(wv: WebView) {
        if (done.get() || destroyed.get()) return
        try {
            wv.evaluateJavascript(PROBE_JS) { res ->
                if (!done.get() && !res.isNullOrBlank() && res.length > 3) {
                    // evaluateJavascript 回传的是 JSON 字符串字面量，反转义后取首个匹配
                    val ids = res.trim().trim('"')
                    if (ids.any { it.isDigit() }) hit(ids)
                }
            }
        } catch (t: Throwable) {
            android.util.Log.d(TAG, "probe skipped: ${t.message}")
        }
    }

    private fun hit(aid: String) {
        if (done.compareAndSet(false, true)) {
            resultRef.set(aid)
            latchRef.get()?.countDown()
        }
    }

    /** 诊断快照：页面标题 + 正文前 180 字（判断是登录墙、验证码还是无结果） */
    private fun snapshot(wv: WebView, tag: String) {
        if (destroyed.get()) return
        try {
            wv.evaluateJavascript(SNAP_JS) { s ->
                if (!s.isNullOrBlank()) {
                    android.util.Log.d(TAG, "snapshot[$tag] " + s.take(240))
                }
            }
        } catch (t: Throwable) {
            android.util.Log.d(TAG, "snapshot skipped: ${t.message}")
        }
    }

    /** 无反斜杠写法：换行用 String.fromCharCode(10)，避开多层转义 */
    private val SNAP_JS = "(function(){try{var t=document.title||'';" +
        "var b=(document.body.innerText||'').split(String.fromCharCode(10)).join(' ').slice(0,180);" +
        "return t+' | '+b;}catch(e){return ''}})()"

    /** 搜索结果里作品链接的 href 列表（换行分隔，保持体积小） */
    private val PROBE_JS = "(function(){try{var h=document.documentElement.innerHTML||'';" +
        "var re=new RegExp('(video|note|slides)/([0-9]{15,25})','g');" +
        "var out=[],m;while((m=re.exec(h))!==null){if(out.indexOf(m[2])<0)out.push(m[2]);if(out.length>=30)break;}" +
        "if(out.length===0){var re2=new RegExp('aweme_id[^0-9]{1,12}([0-9]{15,25})','g');" +
        "while((m=re2.exec(h))!==null){if(out.indexOf(m[1])<0)out.push(m[1]);if(out.length>=30)break;}}" +
        "return out.join(',');}catch(e){return ''}})()"

    @JvmStatic
    fun cleanup() {
        destroyed.set(true)
        mainHandler.post {
            val wv = activeWebView
            activeWebView = null
            if (wv != null) {
                mainHandler.removeCallbacksAndMessages(null)
            }
            wv?.let {
                try {
                    it.stopLoading()
                    it.destroy()
                } catch (t: Throwable) {
                    android.util.Log.w(TAG, "webview destroy: ${t.message}")
                }
                (it.parent as? android.view.ViewGroup)?.removeView(it)
            }
        }
    }
}
