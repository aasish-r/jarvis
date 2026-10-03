package com.jarvis.wellbeing.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.graphics.Color

/**
 * Material3 light scheme mapped from the web tokens. Force light — there is no
 * dark design. `surfaceTint` is transparent so elevation never injects the
 * default Material purple/blue.
 */
private val JarvisLightColorScheme = lightColorScheme(
    primary = BgButtonPrimary,
    onPrimary = TextOncardDark,
    primaryContainer = AccentGoldPale,
    onPrimaryContainer = TextPrimary,
    inversePrimary = AccentGoldSoft,
    secondary = AccentGold,
    onSecondary = TextOncardDark,
    secondaryContainer = AccentGoldPale,
    onSecondaryContainer = TextPrimary,
    tertiary = AccentGoldDark,
    onTertiary = TextOncardDark,
    background = BgPage,
    onBackground = TextPrimary,
    surface = BgCard,
    onSurface = TextPrimary,
    surfaceVariant = BgChip,
    onSurfaceVariant = TextMuted,
    surfaceTint = Color.Transparent,
    surfaceBright = BgPage,
    surfaceDim = BgRail,
    surfaceContainerLowest = BgCard,
    surfaceContainerLow = BgCard,
    surfaceContainer = BgChip,
    surfaceContainerHigh = BgChip,
    surfaceContainerHighest = BgChip,
    inverseSurface = TextPrimary,
    inverseOnSurface = TextOncardDark,
    error = AccentRed,
    onError = TextOncardDark,
    errorContainer = DangerBg,
    onErrorContainer = AccentRedDark,
    outline = BorderDefault,
    outlineVariant = BorderSubtle,
    scrim = Scrim,
)

@Composable
fun JarvisTheme(content: @Composable () -> Unit) {
    CompositionLocalProvider(LocalJarvisTokens provides JarvisTokens()) {
        MaterialTheme(
            colorScheme = JarvisLightColorScheme,
            typography = JarvisTypography,
            shapes = JarvisShapes,
            content = content,
        )
    }
}
