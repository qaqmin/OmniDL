package com.min0777.universaldownloader

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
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
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context))
            }
            initialized = true
        }
    }

    /**
     * 按池隔离的超时守护（P2③：executorPoisoned 全局单标志不区分池——
     * detect 超时会 shutdownNow 掉健康 analyze 池，而 detect 池自身无重建路径。
     * 封装 Guard：每个池独立 poisoned 标志 + 独立重建，互不影响）。
     *
     * 超时返回 error JSON 且带 "timeout": true（P2②：MainActivity 靠它跳过
     * tryExtractImages 兜底，不再双吃第二个 25s）；挂死任务占死 single-thread
     * 池 → 标毒重建（shutdownNow 中断，后续调用换新线程；挂死中的 Chaquopy
     * 线程无法响应中断成为 daemon 泄漏线程，有界：每次超时+1，不阻进程退出）。
     */
    private class Guard(val poolName: String) {
        @Volatile private var executor: ExecutorService = newPool()
        @Volatile private var poisoned = false

        private fun newPool(): ExecutorService = Executors.newSingleThreadExecutor { r ->
            Thread(r).apply { isDaemon = true; name = poolName }
        }

        private fun rebuild() {
            synchronized(this) {
                if (poisoned) {
                    executor.shutdownNow()
                    executor = newPool()
                    poisoned = false
                }
            }
        }

        fun run(timeoutS: Long, fn: () -> String): JSONObject {
            return try {
                rebuild()
                val future = executor.submit<String> { fn() }
                JSONObject(future.get(timeoutS, TimeUnit.SECONDS))
            } catch (e: TimeoutException) {
                poisoned = true
                JSONObject("{\"success\": false, \"timeout\": true, \"error\": \"识别超时（" + timeoutS + "s），请检查网络后重试\"}")
            } catch (e: RejectedExecutionException) {
                // 竞态窗口（标毒与 rebuild 之间池已关闭）→ 重建后重试一次
                synchronized(this) {
                    executor.shutdownNow()
                    executor = newPool()
                    poisoned = false
                }
                try {
                    val future = executor.submit<String> { fn() }
                    JSONObject(future.get(timeoutS, TimeUnit.SECONDS))
                } catch (te: TimeoutException) {
                    poisoned = true
                    JSONObject("{\"success\": false, \"timeout\": true, \"error\": \"识别超时（" + timeoutS + "s），请检查网络后重试\"}")
                } catch (ex: Exception) {
                    JSONObject("{\"success\": false, \"error\": \"识别失败：" + jsonEscape(ex.message?.take(120) ?: "未知") + "\"}")
                }
            } catch (e: Exception) {
                // 消息经 jsonEscape，防字符串拼 JSON 产出非法 JSON 被解析时从本 catch 逃逸
                JSONObject("{\"success\": false, \"error\": \"识别失败：" + jsonEscape(e.message?.take(120) ?: "未知") + "\"}")
            }
        }
    }

    // analyze/extract 共用识别池；detect 纯本地字符串匹配（无网络）独立池；
    // download 用独立池 + 下载级超时（多图/ugoira 合法串行可达数分钟，25s 会误杀）
    private val analyzeGuard = Guard("py-analyze")
    private val detectGuard = Guard("py-detect")
    private val downloadGuard = Guard("py-download")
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

    /**
     * 分析 URL 获取视频信息（带超时守护）
     */
    fun analyzeUrl(url: String): JSONObject {
        init(MyApp.instance)
        return analyzeGuard.run(ANALYZE_TIMEOUT_S) { getModule().callAttr("analyze_url", url).toString() }
    }

    /**
     * 下载视频（带进度回调，回调在 Python 后台线程触发）
     */
    fun downloadVideo(url: String, onProgress: ((Int, String) -> Unit)? = null): JSONObject {
        init(MyApp.instance)
        val module = getModule()
        val result: com.chaquo.python.PyObject = if (onProgress != null) {
            val cbObj = object : DownloadProgressCallback {
                override fun onProgress(pct: Int, speed: String) { onProgress(pct, speed) }
            }
            // Kotlin 对象传给 Python；Python 侧 cb(pct, speed) 直接调用（后台线程）
            module.callAttr("download_video", url, com.chaquo.python.PyObject.fromJava(cbObj))
        } else {
            module.callAttr("download_video", url, null)
        }
        return JSONObject(result.toString())
    }

    /**
     * 下载单张图片（带 300s 下载级守护——P1：裸 callAttr 挂死则 coroutine 不
     * resume，MainActivity 的 isDownloading=false 在 finally 永不执行，入口全
     * 锁死只能重启。用 DOWNLOAD_TIMEOUT_S 而非 25s：多图/ugoira 合法串行可达
     * 数分钟，识别级超时会误杀）。
     */
    fun downloadImage(url: String): JSONObject {
        init(MyApp.instance)
        return downloadGuard.run(DOWNLOAD_TIMEOUT_S) { getModule().callAttr("download_image", url).toString() }
    }

    /**
     * 从网页提取图片列表（带超时守护——若挂死是运行时级，
     * analyze 超时后兜底路径同样会挂死，必须同守护）
     */
    fun extractImages(url: String): JSONObject {
        init(MyApp.instance)
        return analyzeGuard.run(ANALYZE_TIMEOUT_S) { getModule().callAttr("extract_images_from_page", url).toString() }
    }

    /**
     * 检测平台和 URL 类型（带超时守护，独立 detect 池）
     */
    fun detectPlatform(url: String): JSONObject {
        init(MyApp.instance)
        return detectGuard.run(ANALYZE_TIMEOUT_S) { getModule().callAttr("detect_platform", url).toString() }
    }
}
