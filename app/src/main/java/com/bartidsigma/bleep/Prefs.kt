package com.bartidsigma.bleep

import android.content.Context

/** Tiny wrapper over SharedPreferences: settings + Spotify tokens, all stored only on this phone. */
class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("bleep", Context.MODE_PRIVATE)

    var clientId: String
        get() = sp.getString("client_id", "") ?: ""
        set(v) { sp.edit().putString("client_id", v).apply() }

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
