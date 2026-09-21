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

    // 识别超时守护（Tester 第4轮：模拟器网络异常时 Chaquopy callAttr 挂死 →
    // 识别按钮无响应。识别走独立单线程 executor + Future 超时，挂死不占 UI 链路；
    // 超时返回 error JSON，下一次调用换新线程）
    @Volatile private var executorField: ExecutorService = Executors.newSingleThreadExecutor { r ->
        Thread(r).apply { isDaemon = true; name = "py-analyze" }
    }
    // P2④: detect_platform 纯本地字符串匹配（无网络）——独立 executor，
    // 不与 analyze 排队（挂死任务占死 analyze 池时 detect 仍即时返回）
    @Volatile private var detectExecutorField: ExecutorService = Executors.newSingleThreadExecutor { r ->
        Thread(r).apply { isDaemon = true; name = "py-detect" }
    }
    private const val ANALYZE_TIMEOUT_S = 25L

    fun init(context: Context) {
        if (!initialized) {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context))
            }
            initialized = true
        }
    }

    private fun getModule() = Python.getInstance().getModule("downloader")

    /** 超时守护执行：fn 在守护线程跑，超时返回 error JSON（不挂 UI） */
    @Volatile private var executorPoisoned = false

    /** 超时守护执行：fn 在守护线程跑，超时返回 error JSON（不挂 UI） */
    private fun withTimeout(timeoutS: Long, fn: () -> String, executor: ExecutorService? = null): JSONObject {
        return try {
            val future = (executor ?: ensureExecutor()).submit<String> { fn() }
            JSONObject(future.get(timeoutS, TimeUnit.SECONDS))
        } catch (e: TimeoutException) {
            // 挂死任务占死 single-thread executor → 标记重建（旧线程 shutdownNow 中断，后续调用换新线程）
            // P2③: shutdownNow 只是中断，挂死中的 Chaquopy 调用线程无法响应中断 →
            // 该线程成为泄漏的 daemon 线程（守护线程不阻止进程退出，泄漏有界：每次超时+1，重建后不再复用）
            executorPoisoned = true
            JSONObject("{\"success\": false, \"error\": \"识别超时（" + timeoutS + "s），请检查网络后重试\"}")
        } catch (e: RejectedExecutionException) {
            // P2②: 竞态窗口（上一调用刚标毒、本调用 ensureExecutor 前池已关闭）——
            // 直接重建后同步重试一次，不再吞成「识别失败：未知」
            synchronized(this) {
                executorField.shutdownNow()
                executorField = Executors.newSingleThreadExecutor { r ->
                    Thread(r).apply { isDaemon = true; name = "py-analyze" }
                }
                executorPoisoned = false
            }
            try {
                val future = executorField.submit<String> { fn() }
                JSONObject(future.get(timeoutS, TimeUnit.SECONDS))
            } catch (te: TimeoutException) {
                executorPoisoned = true
                JSONObject("{\"success\": false, \"error\": \"识别超时（" + timeoutS + "s），请检查网络后重试\"}")
            } catch (ex: Exception) {
                JSONObject("{\"success\": false, \"error\": \"识别失败：" + jsonEscape(ex.message?.take(120) ?: "未知") + "\"}")
            }
        } catch (e: Exception) {
            // P2①: 消息经 jsonEscape（引号/换行/反斜杠），防字符串拼 JSON 产出非法 JSON
            // 被 org.json 解析时从本 catch 逃逸
            JSONObject("{\"success\": false, \"error\": \"识别失败：" + jsonEscape(e.message?.take(120) ?: "未知") + "\"}")
        }
    }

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

    /** 超时后重建 executor（旧线程已挂死，新调用走新线程） */
    private fun ensureExecutor(): ExecutorService {
        if (executorPoisoned) {
            synchronized(this) {
                if (executorPoisoned) {
                    executorField.shutdownNow()
                    executorField = Executors.newSingleThreadExecutor { r ->
                        Thread(r).apply { isDaemon = true; name = "py-analyze" }
                    }
                    executorPoisoned = false
                }
            }
        }
        return executorField
    }

    /**
     * 分析 URL 获取视频信息（带超时守护）
     */
    fun analyzeUrl(url: String): JSONObject {
        init(MyApp.instance)
        return withTimeout(ANALYZE_TIMEOUT_S, fn = { getModule().callAttr("analyze_url", url).toString() })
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
     * 下载单张图片
     */
    fun downloadImage(url: String): JSONObject {
        init(MyApp.instance)
        val result = getModule().callAttr("download_image", url).toString()
        return JSONObject(result)
    }

    /**
     * 从网页提取图片列表（带超时守护——P1-1：若挂死是运行时级，
     * analyze 超时后兜底路径同样会挂死，必须同守护）
     */
    fun extractImages(url: String): JSONObject {
        init(MyApp.instance)
        return withTimeout(ANALYZE_TIMEOUT_S, fn = { getModule().callAttr("extract_images_from_page", url).toString() })
    }

    /**
     * 检测平台和 URL 类型（带超时守护）
     */
    fun detectPlatform(url: String): JSONObject {
        init(MyApp.instance)
        return withTimeout(ANALYZE_TIMEOUT_S, { getModule().callAttr("detect_platform", url).toString() }, detectExecutorField)
    }
}