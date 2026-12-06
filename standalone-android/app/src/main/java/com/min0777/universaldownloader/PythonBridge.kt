// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException

/**
 * Python 桥接层
 * 通过 Chaquopy 调用 downloader.py 中的函数
 */
object PythonBridge {

    private var initialized = false

    private fun getModule() = Python.getInstance().getModule("downloader")

    fun init(context: Context) {
        if (!initialized) {
            try {
                val overrideDir = java.io.File(context.filesDir, "ytdlp_override").absolutePath
                android.system.Os.setenv("OMNIDL_YTDLP_DIR", overrideDir, true)
            } catch (_: Exception) { }
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context))
            }
            initialized = true
            val savedProxy = context.getSharedPreferences("omnidl_prefs", Context.MODE_PRIVATE)
                .getString("custom_proxy", "") ?: ""
            if (savedProxy.isNotBlank()) {
                try { getModule().callAttr("set_custom_proxy", savedProxy) } catch (_: Exception) { }
            }
        }
    }

    fun getYtdlpInfo(): JSONObject {
        init(MyApp.instance)
        return try {
            JSONObject(getModule().callAttr("get_ytdlp_info").toString())
        } catch (e: Exception) {
            JSONObject().put("success", false).put("version", "unknown").put("error", e.message ?: "")
        }
    }

    fun updateYtdlp(): JSONObject {
        init(MyApp.instance)
        return try {
            JSONObject(getModule().callAttr("update_ytdlp").toString())
        } catch (e: Exception) {
            JSONObject().put("success", false).put("error", e.message ?: "Update failed")
        }
    }


    // analyze/extract 共用识别池；detect 纯本地字符串匹配（无网络）独立池；
    // download 用独立池 + 心跳式看门狗（视频 120s/图片 180s 无进度判停滞 + 1800s 硬顶）
    private val analyzeGuard = Guard("py-analyze", opName = "识别")
    private val detectGuard = Guard("py-detect", opName = "识别")
    private val downloadGuard = Guard("py-download", opName = "下载")
    // downloadVideo 心跳钩子（runWatchdog 传入，进度回调线程经此刷新 lastBeat）
    private val heartbeatRef = java.util.concurrent.atomic.AtomicReference<(() -> Unit)?>(null)
    private const val ANALYZE_TIMEOUT_S = 25L
    private const val DOWNLOAD_TIMEOUT_S = 300L

    /** 最小 JSON 字符串转义（P2①：消息含引号/换行时防 JSONException） */
    private fun jsonEscape(s: String): String {
        val sb = StringBuilder(s.length + 8)
        for (c in s) {
            when (c) {
                '\\' -> sb.append("\\\\")
                '"' -> sb.append("\\\"")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> if (c < ' ') sb.append("\\u%04x".format(c.code)) else sb.append(c)
            }
        }
        return sb.toString()
    }


    /** 抖音纯文本口令判定（纯本地字符串匹配，无网络，可直接在任意线程调用） */
    fun isDouyinHandle(text: String): Boolean {
        return try {
            getModule().callAttr("is_douyin_handle", text).toString() == "1"
        } catch (e: Exception) {
            false
        }
    }

    /** 抖音口令候选列表（搜索 + 逐条探测，约 20s，必须在 IO 线程调用） */
    fun douyinCandidates(text: String): JSONArray {
        return try {
            JSONArray(getModule().callAttr("douyin_candidates", text).toString())
        } catch (e: Exception) {
            JSONArray()
        }
    }

    /**
     * 分析 URL 获取视频信息（带超时守护）
     */
    fun analyzeUrl(url: String): JSONObject {
        init(MyApp.instance)
        return JSONObject(analyzeGuard.run(ANALYZE_TIMEOUT_S) { getModule().callAttr("analyze_url", url).toString() })
    }

    /**
     * 下载视频（带进度回调 + 心跳式看门狗——P1：裸 callAttr 挂死则 coroutine
     * 不 resume，isDownloading 永为 true，识别+下载全死只能杀进程。
     * 1800s 硬顶 + 120s 无进度看门狗：yt-dlp 卡死/网络黑洞 120s 即中止并恢复
     * 入口，合法长下载（HLS 分段推进中）不被误杀）。
     */
    fun downloadVideo(url: String, audioOnly: Boolean = false, maxHeight: Int = 0, onProgress: ((Int, String) -> Unit)? = null): JSONObject {
        init(MyApp.instance)
        val module = getModule()
        // 心跳：进度回调线程每次触发即刷新 runWatchdog 内的 lastBeat（判定「仍在推进」）；
        // callAttr 挂死/无进度时 lastBeat 停更 → 120s 判停滞中止
        val wrappedProgress: ((Int, String) -> Unit)? = onProgress?.let { cb ->
            { pct, speed ->
                heartbeatRef.get()?.invoke()
                cb(pct, speed)
            }
        }
        val cbObj = wrappedProgress?.let {
            object : DownloadProgressCallback {
                override fun onProgress(pct: Int, speed: String) { it(pct, speed) }
            }
        }
        // P1: 看门狗执行——callAttr 在 downloadGuard 线程跑，进度回调刷新心跳；
        // 120s 无进度判停滞、1800s 硬顶，均 future.cancel(true) 恢复入口
        heartbeatRef.set(null)
        val result = JSONObject(downloadGuard.runWatchdog(
            stallS = 120, hardS = 1800, pollS = 10,
        ) { onHeartbeat ->
            heartbeatRef.set(onHeartbeat)  // 进度回调经此刷新 lastBeat
            onHeartbeat()
            val res = if (cbObj != null) {
                module.callAttr("download_video", url, com.chaquo.python.PyObject.fromJava(cbObj), audioOnly, maxHeight)
            } else {
                module.callAttr("download_video", url, null, audioOnly, maxHeight)
            }
            onHeartbeat()
            res.toString()
        })
        heartbeatRef.set(null)
        return result
    }

    /**
     * 下载单张/多图（带心跳看门狗——P1：裸 callAttr 挂死则 coroutine 不
     * resume，MainActivity 的 isDownloading=false 在 finally 永不执行，入口全
     * 锁死只能重启。stallS=180 无进度判停滞 + 1800s 硬顶（推进中顺延）：
     * Python 侧三处多图路径（px/ig/wx）progress_callback 已透传并逐张回调
     * "saved <文件名>"，20 页 Pixiv / 10 图 IG carousel >180s 时只要逐张
     * 在推进就不被误杀）。
     */
    fun downloadImage(url: String, onProgress: ((Int, String) -> Unit)? = null): JSONObject {
        init(MyApp.instance)
        val module = getModule()
        // P2-1: 心跳看门狗——Python 侧每张图回调（progress_callback → "saved <文件名>"）
        // 刷新 lastBeat，合法多图（px 20 页/ig carousel/wx 几十张串行）不误杀；
        // 180s 无进度判停滞、1800s 硬顶（推进中顺延）。partial：收集已落盘文件名，
        // 超时 JSON 带 partial 列表（已下载文件不丢）。
        val partial = java.util.Collections.synchronizedList(mutableListOf<String>())
        val heartbeatRefImg = java.util.concurrent.atomic.AtomicReference<(() -> Unit)?>(null)
        val cbObj = onProgress?.let { cb ->
            object : DownloadProgressCallback {
                override fun onProgress(pct: Int, speed: String) {
                    heartbeatRefImg.get()?.invoke()
                    if (speed.startsWith("saved ")) partial.add(speed.removePrefix("saved "))
                    cb(pct, speed)
                }
            }
        }
        heartbeatRefImg.set(null)
        val result = JSONObject(downloadGuard.runWatchdog(
            stallS = 180, hardS = 1800, pollS = 10,
        ) { onHeartbeat ->
            heartbeatRefImg.set(onHeartbeat)
            onHeartbeat()
            val res = if (cbObj != null) {
                module.callAttr("download_image", url, com.chaquo.python.PyObject.fromJava(cbObj))
            } else {
                module.callAttr("download_image", url, null)
            }
            onHeartbeat()
            res.toString()
        })
        heartbeatRefImg.set(null)
        if (result.optBoolean("timeout") && partial.isNotEmpty()) {
            val arr = org.json.JSONArray(partial)
            result.put("partial_files", arr)
        }
        return result
    }

    /**
     * 从网页提取图片列表（带超时守护——若挂死是运行时级，
     * analyze 超时后兜底路径同样会挂死，必须同守护）
     */
    fun extractImages(url: String): JSONObject {
        init(MyApp.instance)
        return JSONObject(analyzeGuard.run(ANALYZE_TIMEOUT_S) { getModule().callAttr("extract_images_from_page", url).toString() })
    }

    /**
     * 检测平台和 URL 类型（带超时守护，独立 detect 池）
     */
    fun detectPlatform(url: String): JSONObject {
        init(MyApp.instance)
        return JSONObject(detectGuard.run(ANALYZE_TIMEOUT_S) { getModule().callAttr("detect_platform", url).toString() })
    }

    fun applyProxy(proxyUrl: String): String {
        init(MyApp.instance)
        return try {
            getModule().callAttr("set_custom_proxy", proxyUrl).toString()
        } catch (_: Exception) { "" }
    }
}
