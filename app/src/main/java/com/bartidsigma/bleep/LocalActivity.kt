package com.bartidsigma.bleep

import android.net.Uri
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONObject
import android.os.Bundle
import android.webkit.*
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts

class LocalActivity : ComponentActivity() {
    private lateinit var browser: WebView
    private var pending: ValueCallback<Array<Uri>>? = null
    private val picker = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        pending?.onReceiveValue(uri?.let { arrayOf(it) })
        pending = null
    }

    private val worker = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val mutex = Mutex()
    private val prefs by lazy { Prefs(applicationContext) }
    private val api by lazy { SpotifyApi(okhttp3.OkHttpClient(), prefs) }
    private var paused: SpotifyApi.Playback? = null
    @Volatile private var closed = false

    private suspend fun handoff(take: Boolean): String = mutex.withLock {
        val saved = paused
        if (take && closed) return@withLock "error"
        if (take == (saved != null)) return@withLock "ok"
        if (prefs.refreshToken.isNullOrBlank()) return@withLock "offline"
        try {
            val now = api.playback()
            if (take) {
                if (now != null && now.playing) {
                    if (now.deviceId.isBlank() || !api.command("pause?device_id=" + Uri.encode(now.deviceId)))
                        return@withLock "error"
                    paused = now
                }
            } else if (saved != null) {
                if (now == null) return@withLock "error"
                if (!now.playing && now.deviceId == saved.deviceId && now.track.id == saved.track.id &&
                    !api.command("play?device_id=" + Uri.encode(saved.deviceId))) return@withLock "error"
                paused = null
            }
            "ok"
        } catch (_: Exception) { "error" }
    }

    private inner class Bridge {
        @JavascriptInterface fun seed(): String = JSONObject()
            .put("artist", intent.getStringExtra("artist") ?: "")
            .put("title", intent.getStringExtra("title") ?: "").toString()

        @JavascriptInterface fun request(take: Boolean) {
            worker.launch {
                val result = handoff(take)
                withContext(Dispatchers.Main) {
                    if (!closed) browser.evaluateJavascript("window.handoffDone('$result')", null)
                }
            }
        }
    }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        browser = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            addJavascriptInterface(Bridge(), "BleepLocal")
            settings.allowFileAccess = false
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
            }
            webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>,
                                               params: WebChromeClient.FileChooserParams): Boolean {
                    pending?.onReceiveValue(null)
                    pending = callback
                    picker.launch(arrayOf("audio/*"))
                    return true
                }
            }
        }
        setContentView(browser)
        val html = assets.open("local.html").bufferedReader().use { it.readText() }
        browser.loadDataWithBaseURL("https://appassets.androidplatform.net/", html, "text/html", "utf-8", null)
    }

    override fun onDestroy() {
        pending?.onReceiveValue(null)
        pending = null
        closed = true
        browser.destroy()
        worker.launch { handoff(false); worker.cancel() }
        super.onDestroy()
    }
}
