package com.bartidsigma.bleep

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color

data class Palette(val name: String, val bg: Color, val card: Color, val card2: Color, val primary: Color)

// Same order as in the desktop app and as the launcher-icon aliases in the manifest.
val PALETTES = listOf(
    Palette("Limonka", Color(0xFF0B0B0F), Color(0xFF15151C), Color(0xFF22222D), Color(0xFFC6FF3D)),
    Palette("Fiolet", Color(0xFF0D0A14), Color(0xFF171221), Color(0xFF241C33), Color(0xFFB388FF)),
    Palette("Ocean", Color(0xFF08101A), Color(0xFF0F1B2A), Color(0xFF18293D), Color(0xFF2DD4FF)),
    Palette("Słońce", Color(0xFF120C08), Color(0xFF1D140D), Color(0xFF2D2016), Color(0xFFFFA62B)),
    Palette("Róż", Color(0xFF140A10), Color(0xFF201119), Color(0xFF321A28), Color(0xFFFF6FB5))
)

/** The selected palette is Compose state: every composable that reads a colour below redraws when it changes. */
object Pal {
    var index by mutableIntStateOf(0)
}

val CBg: Color get() = PALETTES[Pal.index].bg
val CCard: Color get() = PALETTES[Pal.index].card
val CCard2: Color get() = PALETTES[Pal.index].card2
val CLime: Color get() = PALETTES[Pal.index].primary   // the brand colour (lime in the default palette)

// Meaning colours stay the same in every palette.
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
