package io.github.madicen.themi

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.provider.Settings

/**
 * On a wall, opens Themi when the device starts, and again after an update. Android allows it only once
 * "Display over other apps" is on for Themi (the app's menu asks); without it this does nothing.
 */
class StartUp : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED && intent.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        val kept = Kept(context)
        if (kept.origin == null || kept.kind != Kind.WALL || !Settings.canDrawOverlays(context)) return
        context.startActivity(
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    }
}
