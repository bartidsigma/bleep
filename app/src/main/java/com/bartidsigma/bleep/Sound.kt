package com.bartidsigma.bleep

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import kotlin.math.PI
import kotlin.math.sin
import kotlin.random.Random

enum class Effect(val label: String) { BEEP("Beep"), SILENCE("Cisza"), DUCK("Przycisz"), NOISE("Szum") }

/**
 * Lowers Spotify's stream and plays our sound. The beep uses the ALARM usage because muting
 * STREAM_MUSIC would also mute anything we played on it. Spotify's audio itself is never touched.
 */
class Censor(context: Context, private val prefs: Prefs) {
    private val am = context.getSystemService(AudioManager::class.java)
    private var track: AudioTrack? = null
    private var trackEffect: Effect? = null
    private var setTo = -1
    var active = false
        private set

    fun start(effect: Effect) {
        if (active) return
        val volume = am.getStreamVolume(AudioManager.STREAM_MUSIC)
        // saved on disk BEFORE muting: if the process dies now, the next start can still restore it
        prefs.savedVolume = volume
        setTo = if (effect == Effect.DUCK) volume / 5 else 0
        prefs.mutedTo = setTo
        active = true
        am.setStreamVolume(AudioManager.STREAM_MUSIC, setTo, 0)
        if (effect == Effect.BEEP || effect == Effect.NOISE) play(effect, volume)
    }

    fun stop() {
        track?.pause()
        restore(am, prefs)
        active = false
    }

    private fun play(effect: Effect, musicVolume: Int) {
        if (trackEffect != effect) {
            release()
            track = build(effect)
            trackEffect = effect
        }
        val t = track ?: return
        // make the beep about as loud as the music was, whatever the alarm slider says
        val music = musicVolume.toFloat() / am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        val alarm = am.getStreamVolume(AudioManager.STREAM_ALARM).toFloat() / am.getStreamMaxVolume(AudioManager.STREAM_ALARM)
        t.setVolume(if (alarm > 0f) (music / alarm).coerceIn(0f, 1f) else 0f)
        // ask for headphones / Bluetooth, otherwise "alarm" sounds may also use the phone speaker
        t.preferredDevice = am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).firstOrNull {
            it.type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP || it.type == AudioDeviceInfo.TYPE_WIRED_HEADPHONES ||
                it.type == AudioDeviceInfo.TYPE_WIRED_HEADSET || it.type == AudioDeviceInfo.TYPE_USB_HEADSET
        }
        t.play()
    }

    /** One second of sound, looped: generated here, so no audio files are needed. */
    private fun build(effect: Effect): AudioTrack {
        val rate = 44100
        val data = ShortArray(rate) { i ->
            val v = if (effect == Effect.BEEP) sin(2 * PI * 1000 * i / rate) * 0.6 else Random.nextDouble(-0.25, 0.25)
            (v * Short.MAX_VALUE).toInt().toShort()
        }
        val t = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(rate).setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setTransferMode(AudioTrack.MODE_STATIC)
            .setBufferSizeInBytes(data.size * 2)
            .build()
        t.write(data, 0, data.size)
        t.setLoopPoints(0, data.size, -1)
        return t
    }

    fun release() {
        track?.release()
        track = null
        trackEffect = null
    }

    companion object {
        /** Puts the old volume back, unless the user has changed it in the meantime. */
        fun restore(am: AudioManager, prefs: Prefs) {
            val saved = prefs.savedVolume
            if (saved < 0) return
            try {
                if (am.getStreamVolume(AudioManager.STREAM_MUSIC) == prefs.mutedTo) {
                    am.setStreamVolume(AudioManager.STREAM_MUSIC, saved, 0)
                }
                prefs.savedVolume = -1
            } catch (e: SecurityException) {
                // Do Not Disturb can forbid it; keep the value and try again later
            }
        }
    }
}
