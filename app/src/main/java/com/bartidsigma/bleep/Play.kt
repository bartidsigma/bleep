package com.bartidsigma.bleep

import android.app.SearchManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.MediaStore
import android.widget.Toast

private val spotifyId = Regex("[A-Za-z0-9]{22}")

/**
 * Starts a song in the Spotify app. Songs from playlists have a Spotify id; search results come from
 * Deezer, so for those we send Android's standard "play from search" request. No login or API needed.
 */
fun playInSpotify(context: Context, track: Track) {
    val intent = if (spotifyId.matches(track.id)) {
        Intent(Intent.ACTION_VIEW, Uri.parse("spotify:track:${track.id}"))
    } else {
        Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH)
            .putExtra(MediaStore.EXTRA_MEDIA_FOCUS, MediaStore.Audio.Media.ENTRY_CONTENT_TYPE)
            .putExtra(MediaStore.EXTRA_MEDIA_ARTIST, track.artist)
            .putExtra(MediaStore.EXTRA_MEDIA_TITLE, track.title)
            .putExtra(SearchManager.QUERY, "${track.title} ${track.artist}")
    }
    try {
        context.startActivity(intent.setPackage("com.spotify.music"))
    } catch (e: ActivityNotFoundException) {
        Toast.makeText(context, "Nie znalazłem aplikacji Spotify.", Toast.LENGTH_LONG).show()
    }
}
