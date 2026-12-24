package dev.omalauncher.backup

import android.util.Log
import androidx.annotation.WorkerThread
import dev.omalauncher.storage.LauncherData
import dev.omalauncher.upgrade.writeAtomically
import java.io.File
import java.io.IOException

interface PrefsAccess {
    fun read(name: String): Map<String, Any>

    fun change(
        name: String,
        remove: Set<String>,
        put: Map<String, Any>,
    )
}

fun PrefsAccess.saved(parts: Set<BackupPart>): SavedPrefs =
    BackupContents.prefs.mapValues { (name, prefs) -> read(name).filterKeys { prefs.partOf(it) in parts } }.filterValues { it.isNotEmpty() }

enum class SwapOutcome {
    Imported,
    Failed,
}

class BackupSwap(
    private val filesDir: File,
    private val prefs: PrefsAccess,
) {
    private val dir = File(filesDir, BackupContents.DIR)
    private val ready = File(dir, "ready")
    private val previous = File(dir, "previous")
    val staging = File(dir, "staging")

    @WorkerThread
    fun clearStaging() = LauncherData.deleteTree(staging)

    @WorkerThread
    fun commit() {
        LauncherData.deleteTree(previous)
        move(staging, ready)
    }

    fun pending() = ready.exists()

    @WorkerThread
    fun apply(): SwapOutcome {
        val outcome =
            try {
                val parts = BackupFile.info(File(ready, BackupFile.MANIFEST).readText()).parts
                try {
                    if (BackupPart.Home in parts) keepOwnWidgets()
                    for (path in parts.flatMap { it.roots }) swap(path)
                    swapPrefs(parts)
                    SwapOutcome.Imported
                } catch (e: Exception) {
                    rollBack(parts)
                    throw e
                }
            } catch (e: Exception) {
                Log.e("backup", "import failed", e)
                SwapOutcome.Failed
            }
        runCatching { LauncherData.deleteTree(ready) }
        runCatching { LauncherData.deleteTree(previous) }
        return outcome
    }

    private fun keepOwnWidgets() {
        val done = File(ready, "merged")
        if (done.exists()) return
        WidgetMerge(filesDir, ready).keepOwn()
        done.createNewFile()
    }

    private fun swap(path: String) {
        val new = File(ready, "${BackupFile.FILES}/$path")
        if (!new.exists()) return
        val current = File(filesDir, path)
        val old = File(previous, "${BackupFile.FILES}/$path")
        if (path == WORKSPACE_ROOT && current.isDirectory) {
            mergeDirectory(new, current, old)
            return
        }
        if (current.exists()) {
            move(current, old)
        } else {
            old.parentFile?.mkdirs()
            absent(old).createNewFile()
        }
        move(new, current)
    }

    private fun mergeDirectory(
        src: File,
        dst: File,
        backup: File,
    ) {
        for (file in src.walkTopDown().filter { it.isFile }) {
            val rel = file.relativeTo(src).invariantSeparatorsPath
            val target = File(dst, rel)
            val old = File(backup, rel)
            if (target.exists()) {
                move(target, old)
            } else {
                old.parentFile?.mkdirs()
                absent(old).createNewFile()
            }
            move(file, target)
        }
    }

    private fun absent(file: File) = File("${file.path}.absent")

    private fun swapPrefs(parts: Set<BackupPart>) {
        val new = File(ready, BackupFile.PREFS)
        if (!new.exists()) return
        val old = File(previous, BackupFile.PREFS)
        if (!old.exists()) writeAtomically(old, BackupFile.encodePrefs(prefs.saved(parts)).toByteArray())
        put(BackupFile.decodePrefs(new.readText(), parts), parts)
        if (!new.delete()) throw IOException("can't delete $new")
    }

    private fun put(
        values: SavedPrefs,
        parts: Set<BackupPart>,
    ) {
        for ((name, saved) in BackupContents.prefs) {
            val put = values[name].orEmpty()
            prefs.change(name, prefs.read(name).keys.filter { saved.partOf(it) in parts }.toSet() + saved.clearedWith(parts) - put.keys, put)
        }
    }

    private fun rollBack(parts: Set<BackupPart>) {
        for (path in parts.flatMap { it.roots }) {
            val old = File(previous, "${BackupFile.FILES}/$path")
            val current = File(filesDir, path)
            if (path == WORKSPACE_ROOT && old.isDirectory) {
                runCatching { rollBackMerged(old, current) }
                continue
            }
            if (!old.exists() && !absent(old).exists()) continue
            runCatching {
                LauncherData.deleteTree(current)
                if (old.exists()) move(old, current)
            }
        }
        val old = File(previous, BackupFile.PREFS)
        if (old.exists()) runCatching { put(BackupFile.decodePrefs(old.readText(), parts), parts) }
    }

    private fun rollBackMerged(
        backup: File,
        current: File,
    ) {
        for (file in backup.walkTopDown().filter { it.isFile }) {
            val rel = file.relativeTo(backup).invariantSeparatorsPath
            if (rel.endsWith(".absent")) {
                File(current, rel.removeSuffix(".absent")).delete()
            } else {
                val target = File(current, rel)
                target.delete()
                move(file, target)
            }
        }
    }

    private fun move(
        from: File,
        to: File,
    ) {
        to.parentFile?.mkdirs()
        if (!from.renameTo(to)) throw IOException("can't move $from to $to")
    }

    private companion object {
        const val WORKSPACE_ROOT = "arch/root"
    }
}
