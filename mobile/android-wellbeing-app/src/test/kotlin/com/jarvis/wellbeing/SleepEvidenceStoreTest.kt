package com.jarvis.wellbeing

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/**
 * Exercises the file-backed sleep-evidence store on the JVM: the real JSON
 * encode/decode, retention-safe replacement, and the corrupt-file fallback.
 */
class SleepEvidenceStoreTest {
    @get:Rule
    val temp = TemporaryFolder()

    private lateinit var file: File
    private lateinit var store: SleepEvidenceStore

    @Before
    fun setUp() {
        file = File(temp.root, SleepEvidenceStore.FILE_NAME)
        store = SleepEvidenceStore(file)
    }

    @Test
    fun missingFileReadsAsEmpty() {
        assertTrue(store.snapshot().isEmpty)
    }

    @Test
    fun saveThenLoadRoundTripsEveryList() {
        val snapshot = SleepEvidence.EvidenceSnapshot(
            activityWindows = listOf(
                SleepEvidence.ActivityWindow(
                    1_000L,
                    2_000L,
                    SleepEvidence.ActivityKind.INACTIVE,
                ),
            ),
            sleepSessions = listOf(
                SleepEvidence.SleepSession(
                    sourceId = "hc-1",
                    startMs = 3_000L,
                    endMs = 4_000L,
                    sourceLabel = "com.google.android.apps.healthdata",
                    stageMinutes = mapOf("deep" to 95, "rem" to 40),
                ),
            ),
            sleepWindows = listOf(
                SleepEvidence.SleepWindow(
                    startMs = 3_000L,
                    endMs = 4_000L,
                    source = SleepEvidence.SleepSource.HEALTH_CONNECT,
                    confidence = SleepEvidence.SleepConfidence.HIGH,
                    evidence = SleepEvidence.SleepWindowEvidence(
                        sleepSessions = 1,
                        activityGapMinutes = 0,
                        stageMinutes = mapOf("deep" to 95, "rem" to 40),
                    ),
                ),
            ),
        )
        store.save(snapshot)
        assertEquals(snapshot, store.snapshot())
    }

    @Test
    fun corruptFileReadsAsEmptyAndIsReplacedOnNextWrite() {
        file.writeText("{not json", Charsets.UTF_8)
        assertTrue(store.snapshot().isEmpty)

        store.save(
            SleepEvidence.EvidenceSnapshot(
                activityWindows = listOf(
                    SleepEvidence.ActivityWindow(
                        1_000L,
                        2_000L,
                        SleepEvidence.ActivityKind.ACTIVE,
                    ),
                ),
            ),
        )
        assertEquals(1, store.snapshot().activityWindows.size)
    }

    @Test
    fun clearDeletesTheFile() {
        store.save(
            SleepEvidence.EvidenceSnapshot(
                activityWindows = listOf(
                    SleepEvidence.ActivityWindow(
                        1_000L,
                        2_000L,
                        SleepEvidence.ActivityKind.ACTIVE,
                    ),
                ),
            ),
        )
        store.clear()
        assertTrue(store.snapshot().isEmpty)
        assertTrue(!file.exists())
    }

    @Test
    fun unknownFieldsAndConfidenceAreTolerated() {
        file.writeText(
            """
            {
              "version": 99,
              "future_field": {"a": 1},
              "activity_windows": [
                {"start_ms": 1000, "end_ms": 2000, "kind": "inactive", "extra": true}
              ],
              "sleep_sessions": [
                {"source_id": "x", "start_ms": 1000, "end_ms": 2000,
                 "source_label": "watch", "stages": [1, 2], "stage_minutes": {"deep": 30}}
              ],
              "sleep_windows": [
                {"start_ms": 1000, "end_ms": 2000, "source": "health_connect",
                 "confidence": "certain", "evidence": {"sleep_sessions": 1,
                 "activity_gap_minutes": 0, "stage_minutes": {"deep": 30}}}
              ]
            }
            """.trimIndent(),
            Charsets.UTF_8,
        )
        val snapshot = store.snapshot()
        assertEquals(1, snapshot.activityWindows.size)
        assertEquals(1, snapshot.sleepSessions.size)
        assertEquals(30, snapshot.sleepSessions.single().stageMinutes["deep"])
        assertEquals(SleepEvidence.SleepConfidence.LOW, snapshot.sleepWindows.single().confidence)
    }

    @Test
    fun invalidRowsAreSkippedRatherThanCrashing() {
        file.writeText(
            """
            {
              "activity_windows": [
                {"start_ms": 2000, "end_ms": 1000, "kind": "inactive"},
                {"start_ms": 1000, "end_ms": 2000, "kind": "sideways"}
              ],
              "sleep_sessions": [
                {"source_id": "", "start_ms": 1000, "end_ms": 2000}
              ],
              "sleep_windows": [
                {"start_ms": 1000, "end_ms": 2000, "source": "guesswork"}
              ]
            }
            """.trimIndent(),
            Charsets.UTF_8,
        )
        assertTrue(store.snapshot().isEmpty)
    }
}
