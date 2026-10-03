package com.jarvis.wellbeing.ui.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Shapes
import androidx.compose.ui.unit.dp

/**
 * Radius tokens from `docs/design-system.md` §2.4.
 *
 * `pill` (14dp) is not a Material3 slot; expose it as [JarvisPill].
 */
val JarvisShapes = Shapes(
    small = RoundedCornerShape(4.dp),
    medium = RoundedCornerShape(6.dp),
    large = RoundedCornerShape(8.dp),
)

val JarvisPill = RoundedCornerShape(14.dp)
