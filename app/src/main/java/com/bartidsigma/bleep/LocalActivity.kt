package com.bartidsigma.bleep

import android.net.Uri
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

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        browser = WebView(this).apply {
            settings.javaScriptEnabled = true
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
        browser.destroy()
        super.onDestroy()
    }
}
