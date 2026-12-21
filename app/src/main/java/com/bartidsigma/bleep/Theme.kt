package com.bartidsigma.bleep

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

// Palette: near-black background, lime for the brand, red for "bleeped" words.
val CBg = Color(0xFF0B0B0F)
val CCard = Color(0xFF15151C)
val CCard2 = Color(0xFF22222D)
val CLime = Color(0xFFC6FF3D)
val CRed = Color(0xFFFF3B4A)
val CGreen = Color(0xFF3DDC97)
val CAmber = Color(0xFFFFB84D)
val CMuted = Color(0xFF8A8A99)
val CText = Color(0xFFEDEDF2)

@Composable
fun BleepTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = CLime,
            onPrimary = Color.Black,
            background = CBg,
            onBackground = CText,
            surface = CCard,
            onSurface = CText,
            surfaceVariant = CCard2,
            onSurfaceVariant = CMuted,
            error = CRed
        ),
        content = content
    )
}
