package com.bartidsigma.bleep

import android.content.Context

// A Spotify Client ID is a public identifier (PKCE login uses no secret), so it is safe to ship as a default.
private const val DEFAULT_CLIENT_ID = "e87c4af37c3546549611482d2026f9dc"

/** Tiny wrapper over SharedPreferences: settings + Spotify tokens, all stored only on this phone. */
class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("bleep", Context.MODE_PRIVATE)

    var clientId: String
        get() = sp.getString("client_id", DEFAULT_CLIENT_ID) ?: DEFAULT_CLIENT_ID
        set(v) { sp.edit().putString("client_id", v).apply() }

    var palette: Int
        get() = sp.getInt("palette", 0)
        set(v) { sp.edit().putInt("palette", v).apply() }

    var includeMild: Boolean
        get() = sp.getBoolean("mild", true)
        set(v) { sp.edit().putBoolean("mild", v).apply() }

    var censor: Boolean
        get() = sp.getBoolean("censor", true)
        set(v) { sp.edit().putBoolean("censor", v).apply() }

    var customWords: String
        get() = sp.getString("custom_words", "") ?: ""
        set(v) { sp.edit().putString("custom_words", v).apply() }

    var accessToken: String
        get() = sp.getString("access", "") ?: ""
        set(v) { sp.edit().putString("access", v).apply() }

    var refreshToken: String
        get() = sp.getString("refresh", "") ?: ""
        set(v) { sp.edit().putString("refresh", v).apply() }

    var expiresAt: Long
        get() = sp.getLong("expires", 0L)
        set(v) { sp.edit().putLong("expires", v).apply() }

    // PKCE helpers, only alive between "open browser" and "back in the app"
    var verifier: String
        get() = sp.getString("verifier", "") ?: ""
        set(v) { sp.edit().putString("verifier", v).apply() }

    var state: String
        get() = sp.getString("state", "") ?: ""
        set(v) { sp.edit().putString("state", v).apply() }

    val loggedIn: Boolean get() = refreshToken.isNotEmpty()

    fun clearTokens() {
        sp.edit().remove("access").remove("refresh").remove("expires").apply()
    }
}
