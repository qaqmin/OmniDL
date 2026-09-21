package com.min0777.universaldownloader

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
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
    private fun withTimeout(timeoutS: Long, fn: () -> String): JSONObject {
        return try {
            val future = ensureExecutor().submit<String> { fn() }
            JSONObject(future.get(timeoutS, TimeUnit.SECONDS))
        } catch (e: TimeoutException) {
            // 挂死任务占死 single-thread executor → 标记重建（旧线程 shutdownNow 中断，后续调用换新线程）
            executorPoisoned = true
            JSONObject("{\"success\": false, \"error\": \"识别超时（" + timeoutS + "s），请检查网络后重试\"}")
        } catch (e: Exception) {
            JSONObject("{\"success\": false, \"error\": \"识别失败：" + (e.message?.take(120) ?: "未知") + "\"}")
        }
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
        return withTimeout(ANALYZE_TIMEOUT_S) { getModule().callAttr("analyze_url", url).toString() }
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
     * 从网页提取图片列表
     */
    fun extractImages(url: String): JSONObject {
        init(MyApp.instance)
        val result = getModule().callAttr("extract_images_from_page", url).toString()
        return JSONObject(result)
    }

    /**
     * 检测平台和 URL 类型（带超时守护）
     */
    fun detectPlatform(url: String): JSONObject {
        init(MyApp.instance)
        return withTimeout(ANALYZE_TIMEOUT_S) { getModule().callAttr("detect_platform", url).toString() }
    }
}