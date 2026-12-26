package android.os

import io.rocketruckus.game.Js

class Bundle

object Build { object VERSION { const val SDK_INT = 35 } }

object SystemClock { fun uptimeMillis() = Js.now().toLong() }
