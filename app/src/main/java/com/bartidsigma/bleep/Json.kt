package com.bartidsigma.bleep

import org.json.JSONObject

/**
 * org.json turns a JSON null into the string "null" when you call optString(),
 * which would leak into the UI. This returns a real Kotlin null instead.
 */
fun JSONObject.str(key: String): String? {
    if (isNull(key)) return null
    val v = optString(key, "")
    return if (v.isBlank()) null else v
}
