package com.bartidsigma.bleep

import android.net.Uri
import android.provider.MediaStore
import android.content.ContentUris
import android.os.Build
import android.content.pm.PackageManager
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

    private val audioPermission get() = if (Build.VERSION.SDK_INT >= 33)
        android.Manifest.permission.READ_MEDIA_AUDIO else android.Manifest.permission.READ_EXTERNAL_STORAGE
    private val permission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { openPlayer() }
    private var fallbackUsed = false

    private fun localAudio(): WebResourceResponse {
        val missing = WebResourceResponse("text/plain", null, 404, "Missing", emptyMap(), null)
        if (checkSelfPermission(audioPermission) != PackageManager.PERMISSION_GRANTED) return missing
        val artist = intent.getStringExtra("artist") ?: return missing
        val title = intent.getStringExtra("title") ?: return missing
        val table = MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
        val cols = arrayOf("_id", "mime_type", "_size", "duration")
        val where = "artist = ? COLLATE NOCASE AND title = ? COLLATE NOCASE"
        return try {
            contentResolver.query(table, cols, where, arrayOf(artist, title), null)?.use { rows ->
                while (rows.moveToNext()) {
                    if (rows.getLong(2) !in 1L..33554432L) continue
                    val seconds = intent.getIntExtra("seconds", 0)
                    if (seconds > 0 && kotlin.math.abs(rows.getLong(3)/1000 - seconds) > 4) continue
                    val uri = ContentUris.withAppendedId(table, rows.getLong(0))
                    val stream = contentResolver.openInputStream(uri) ?: continue
                    return WebResourceResponse(rows.getString(1) ?: "audio/mpeg", null, stream)
                }
            }
            missing
        } catch (_: Exception) { missing }
    }

    private inner class Bridge {
        @JavascriptInterface fun fallback() {
            runOnUiThread {
                if (closed || fallbackUsed || !intent.hasExtra("title")) return@runOnUiThread
                fallbackUsed = true
                val track = Track(intent.getStringExtra("id").orEmpty(), intent.getStringExtra("title").orEmpty(),
                    intent.getStringExtra("artist").orEmpty(), "", intent.getIntExtra("seconds", 0), false, null)
                playSong(this@LocalActivity, track)
            }
        }

        @JavascriptInterface fun seed(): String = JSONObject()
            .put("artist", intent.getStringExtra("artist") ?: "")
            .put("title", intent.getStringExtra("title") ?: "")
            .put("duration", intent.getIntExtra("seconds", 0)).toString()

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
        if (intent.hasExtra("title") && checkSelfPermission(audioPermission) != PackageManager.PERMISSION_GRANTED)
            permission.launch(audioPermission)
        else openPlayer()
    }

    private fun openPlayer() {
        if (closed || ::browser.isInitialized) return
        browser = WebView(this).apply {
            settings.domStorageEnabled = true
            settings.javaScriptEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            addJavascriptInterface(Bridge(), "BleepLocal")
            settings.allowFileAccess = false
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                    if (request.url.toString() == "https://appassets.androidplatform.net/selected-audio") localAudio()
                    else null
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
        if (::browser.isInitialized) browser.destroy()
        worker.launch { handoff(false); worker.cancel() }
        super.onDestroy()
    }
}
