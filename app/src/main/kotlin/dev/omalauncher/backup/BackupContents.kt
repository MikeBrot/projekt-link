package dev.omalauncher.backup

import dev.omalauncher.linux.LinuxAppList

enum class BackupPart(
    val id: String,
    val folders: List<String> = emptyList(),
    val singleFiles: List<String> = emptyList(),
) {
    Home("home", listOf("home", "widgets", "widget-state", "widget-picked"), listOf("launcher-managed.json")),
    Keys("keys"),
    Style("style", listOf("style", "themes", "backgrounds")),
    Settings("settings", singleFiles = listOf("voice/settings.json")),
    LinuxApps("linux-apps", singleFiles = listOf(LinuxAppList.FILE)),
    Workspace("workspace", listOf("arch/root")),
    ;

    val roots get() = folders + singleFiles

    companion object {
        fun ofFile(path: String) =
            entries.firstOrNull { part ->
                path in part.singleFiles || part.folders.any { folder -> path == folder || path.startsWith("$folder/") }
            }
    }
}

object BackupContents {
    const val DIR = "backup"
    const val MAX_WORKSPACE_FILE_BYTES = 128L shl 20

    private val widgetCaches = setOf(".errors", ".check", ".inbox", ".preview", ".review", ".removed")

    val workspaceExcluded =
        setOf(
            ".cache",
            "node_modules",
            ".gradle",
            ".npm",
            ".cargo",
            ".ollama",
            "__pycache__",
            ".venv",
            "venv",
            "target",
            ".Trash",
        )

    val leftOutFiles =
        setOf(
            DIR,
            "arch", "tmp", "tmp-discarded", "xdg", "sys", "proc", "keymap.xkb", "bwrap-shim", "launcher-font",
            "rootfs-steps.json", "setup-agents", "updates.json", "managed.json",
            "omarchy", "link", "voice", "voip-calls.json", "shader-guard.json", "announcements.json", "halloffame.txt",
        )

    class Prefs(
        private val part: BackupPart? = null,
        val keys: Map<String, BackupPart> = emptyMap(),
        val leftOut: Set<String> = emptySet(),
        private val leftOutPrefix: String? = null,
        private val cleared: Set<String> = emptySet(),
    ) {
        fun partOf(key: String): BackupPart? = keys[key] ?: part?.takeUnless { key in leftOut || (leftOutPrefix != null && key.startsWith(leftOutPrefix)) }

        fun clearedWith(parts: Set<BackupPart>) = if (part in parts) cleared else emptySet()
    }

    val prefs =
        mapOf(
            "launcher" to
                Prefs(
                    keys =
                        mapOf(
                            "home_layout_written" to BackupPart.Home,
                            "gesture_swipe_up" to BackupPart.Style,
                            "gestures_in_style" to BackupPart.Style,
                            "terminal_font" to BackupPart.Style,
                            "terminal_text" to BackupPart.Style,
                            "language" to BackupPart.Settings,
                            "proot_cpu_pinning" to BackupPart.Settings,
                        ),
                    leftOut = setOf("setup_done", "linux_stopped", "home_role_asked", "gpu_wanted", "gpu_checked_build", "gpu_device", "strip_height_px", "strip_width_px"),
                ),
            "shortcuts" to Prefs(BackupPart.Home),
            "widget_grid" to Prefs(BackupPart.Home, leftOutPrefix = "portrait_rows_"),
            "themes" to Prefs(BackupPart.Style, leftOut = setOf("rendered_by"), cleared = setOf("rendered_by")),
            "modes" to Prefs(BackupPart.Settings),
            "editor" to Prefs(keys = mapOf("wrap" to BackupPart.Settings), leftOut = setOf("recent")),
            "speech" to Prefs(BackupPart.Settings),
            "announcements" to Prefs(BackupPart.Settings),
        )

    val leftOutPrefs = setOf("app_usage", "github", "link", "calls", "steps", "screen_agent", "permissions_refused")

    fun savesFile(path: String): Boolean {
        if (BackupPart.entries.any { path in it.singleFiles }) return true
        val parts = path.split('/')
        if (parts.size < 2 || parts.any { it.isEmpty() || it == "." || it == ".." }) return false
        val name = parts[1]
        return when (parts[0]) {
            "widgets" -> name !in widgetCaches && !name.endsWith(".tmp")
            "widget-state" -> parts.size == 2 && name.endsWith(".json")
            "style", "home" -> name != "errors.txt" && !name.startsWith(".")
            "themes", "backgrounds", "widget-picked" -> !name.endsWith(".part")
            "arch" ->
                parts.size >= 3 &&
                    name == "root" &&
                    parts.drop(2).none { it in workspaceExcluded } &&
                    !parts.last().endsWith(".tmp") &&
                    !parts.last().endsWith(".part")
            else -> false
        }
    }

    fun normalizeLegacyPath(raw: String): String? {
        var p = raw.replace('\\', '/').trimStart('/')
        while (p.startsWith("./")) p = p.removePrefix("./")
        if (p.isEmpty() || p.endsWith("/")) return null
        val wrappers = listOf("files/", "omalauncher/", "omalauncher-backup/", "backup/")
        for (prefix in wrappers) {
            if (p.startsWith(prefix)) p = p.removePrefix(prefix)
        }
        val mapped =
            when {
                p.startsWith("root/.config/omalauncher/widgets/") -> "widgets/" + p.removePrefix("root/.config/omalauncher/widgets/")
                p.startsWith(".config/omalauncher/widgets/") -> "widgets/" + p.removePrefix(".config/omalauncher/widgets/")
                p.startsWith("root/.config/omalauncher/style/") -> "style/" + p.removePrefix("root/.config/omalauncher/style/")
                p.startsWith(".config/omalauncher/style/") -> "style/" + p.removePrefix(".config/omalauncher/style/")
                p.startsWith("root/.config/omalauncher/home/") -> "home/" + p.removePrefix("root/.config/omalauncher/home/")
                p.startsWith(".config/omalauncher/home/") -> "home/" + p.removePrefix(".config/omalauncher/home/")
                p.startsWith("root/.config/omarchy/themes/") -> "themes/" + p.removePrefix("root/.config/omarchy/themes/")
                p.startsWith(".config/omarchy/themes/") -> "themes/" + p.removePrefix(".config/omarchy/themes/")
                p.startsWith("root/.config/omarchy/backgrounds/") -> "backgrounds/" + p.removePrefix("root/.config/omarchy/backgrounds/")
                p.startsWith(".config/omarchy/backgrounds/") -> "backgrounds/" + p.removePrefix(".config/omarchy/backgrounds/")
                p.startsWith("root-home/") -> "arch/root/" + p.removePrefix("root-home/")
                p.startsWith("root/") -> "arch/root/" + p.removePrefix("root/")
                else -> p
            }
        return mapped.takeIf(::savesFile)
    }
}
