package com.example.witnessworld

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                Surface(modifier = Modifier.fillMaxSize()) {
                    WitnessWorldApp()
                }
            }
        }
    }
}

object Api {
    val BASE_URL: String = BuildConfig.API_BASE_URL.trimEnd('/')
    private val client = OkHttpClient()

    @Throws(Exception::class)
    fun get(path: String): String {
        val request = Request.Builder().url(BASE_URL + path).build()
        return client.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IllegalStateException("HTTP ${response.code}: $body")
            }
            body
        }
    }

    fun post(path: String, body: JSONObject): JSONObject {
        val requestBody = body.toString().toRequestBody("application/json; charset=utf-8".toMediaType())
        val request = Request.Builder()
            .url(BASE_URL + path)
            .post(requestBody)
            .build()
        return client.newCall(request).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IllegalStateException("HTTP ${response.code}: $text")
            }
            JSONObject(text)
        }
    }
}

data class ActionItem(
    val id: String,
    val actionType: String,
    val title: String,
    val coherence: Double,
    val depthDelta: Double,
    val loveScore: Double,
    val investorCount: Int,
    val localFundingCandidate: Boolean
)

data class BeoProfile(
    val beoId: String,
    val displayName: String,
    val depth: Double,
    val coherence: Double,
    val loveScore: Double,
    val archetype: String?,
    val signalType: String?,
    val fundingEligible: Boolean,
    val certificationLabel: String?,
    val matchNames: List<String>,
    val entropy: Double?,
    val negativeSpace: Double,
    val brtPhase: String?,
    val genomicSignature: String?,
    val reflexivityFlag: Boolean?,
    val fundedUnits: Int
)

data class DirectoryItem(
    val beoId: String,
    val displayName: String,
    val archetype: String?,
    val depth: Double,
    val coherence: Double,
    val fundingEligible: Boolean
)

fun parseActions(text: String): List<ActionItem> {
    val array = JSONArray(text)
    return (0 until array.length()).map { index ->
        val item = array.getJSONObject(index)
        val eligibility = item.optJSONObject("funding_eligibility")
        ActionItem(
            id = item.optString("id", ""),
            actionType = item.optString("action_type", "action"),
            title = item.optString("title", ""),
            coherence = item.optDouble("coherence", 0.0),
            depthDelta = item.optDouble("depth_delta", 0.0),
            loveScore = item.optDouble("love_score", 0.0),
            investorCount = item.optInt("investor_count", 0),
            localFundingCandidate = eligibility?.optBoolean("eligible", false) == true || item.optBoolean("local_funding_candidate", false)
        )
    }
}

fun parseDirectory(text: String): List<DirectoryItem> {
    val array = JSONArray(text)
    return (0 until array.length()).mapNotNull { index ->
        val item = array.optJSONObject(index) ?: return@mapNotNull null
        val eligibility = item.optJSONObject("funding_eligibility")
        DirectoryItem(
            beoId = item.optString("beo_id", ""),
            displayName = item.optString("display_name", "Unnamed BEO"),
            archetype = item.optString("archetype", null),
            depth = item.optDouble("depth", 0.0),
            coherence = item.optDouble("coherence", 0.0),
            fundingEligible = eligibility?.optBoolean("eligible", false) == true
        )
    }
}

fun parseBeo(text: String): BeoProfile? {
    return try {
        val obj = JSONObject(text)
        val entity = obj.optJSONObject("entity")
        val stats = obj.optJSONObject("stats")
        val snapshot = obj.optJSONObject("snapshot")
        val eligibility = obj.optJSONObject("funding_eligibility")
        val policy = obj.optJSONObject("automatic_policy")
        val grow = obj.optJSONObject("grow")
        val latest = obj.optJSONObject("latest_action")
        val profileRecord = obj.optJSONObject("profile")
        val matches = policy?.optJSONArray("matches")
        val matchNames = if (matches == null) emptyList() else (0 until matches.length()).mapNotNull { index ->
            matches.optJSONObject(index)?.optString("display_name", "")?.takeIf { it.isNotBlank() }
        }
        BeoProfile(
            beoId = obj.optString("beo_id", ""),
            displayName = entity?.optString("display_name", "").orEmpty(),
            depth = stats?.optDouble("depth", 0.0) ?: 0.0,
            coherence = stats?.optDouble("coherence", 0.0) ?: 0.0,
            loveScore = stats?.optDouble("love_score", 0.0) ?: 0.0,
            archetype = snapshot?.optString("archetype", null) ?: profileRecord?.optString("archetype", null) ?: latest?.optString("archetype", null),
            signalType = grow?.optString("signal_type", null) ?: snapshot?.optString("signal_type", null) ?: latest?.optString("signal_type", null),
            fundingEligible = eligibility?.optBoolean("eligible", false) == true,
            certificationLabel = eligibility?.optString("certification_label", null),
            matchNames = matchNames,
            entropy = grow?.optDouble("entropy", Double.NaN)?.takeIf { it.isFinite() }
                ?: snapshot?.optDouble("entropy", Double.NaN)?.takeIf { it.isFinite() },
            negativeSpace = grow?.optDouble("negative_space", Double.NaN)?.takeIf { it.isFinite() }
                ?: stats?.optDouble("negative_space", 0.0) ?: 0.0,
            brtPhase = grow?.optString("brt_phase", null) ?: snapshot?.optString("brt_phase", null) ?: latest?.optString("brt_phase", null),
            genomicSignature = grow?.optString("genomic_signature", null) ?: latest?.optString("genomic_signature", null) ?: snapshot?.optString("genomic_signature", null),
            reflexivityFlag = if (grow != null && !grow.isNull("reflexivity_flag")) grow.optBoolean("reflexivity_flag", false) else null,
            fundedUnits = grow?.optInt("funded_units", 0) ?: profileRecord?.optInt("funded_units", 0) ?: 0
        )
    } catch (e: Exception) {
        null
    }
}

@Composable
fun WitnessWorldApp() {
    var screen by remember { mutableStateOf("feed") }
    var actions by remember { mutableStateOf<List<ActionItem>>(emptyList()) }
    var directory by remember { mutableStateOf<List<DirectoryItem>>(emptyList()) }
    var profile by remember { mutableStateOf<BeoProfile?>(null) }
    var message by remember { mutableStateOf("Loading from the local API...") }

    LaunchedEffect(screen) {
        message = "Loading from the local API..."
        try {
            when (screen) {
                "feed" -> actions = withContext(Dispatchers.IO) {
                    parseActions(Api.get("/api/feed?limit=20"))
                }
                "directory" -> directory = withContext(Dispatchers.IO) {
                    parseDirectory(Api.get("/api/beo/directory"))
                }
                "profile" -> profile = withContext(Dispatchers.IO) {
                    val items = parseDirectory(Api.get("/api/beo/directory"))
                    val first = items.firstOrNull()
                    if (first == null) null else parseBeo(Api.get("/api/beo/" + first.beoId))
                }
            }
            message = ""
        } catch (e: Exception) {
            message = "Could not reach the local API. Is it running? (${e.message})"
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        Text("Witness World", style = MaterialTheme.typography.headlineSmall)
        Text("Local preview client. Local accounting units only; no money moves.")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { screen = "feed" }) { Text("Feed") }
            Button(onClick = { screen = "directory" }) { Text("BEOs") }
            Button(onClick = { screen = "profile" }) { Text("First BEO") }
        }
        if (message.isNotEmpty()) {
            Text(message, style = MaterialTheme.typography.bodyMedium)
        }
        when (screen) {
            "feed" -> actions.forEach { action ->
                Column(modifier = Modifier.fillMaxWidth()) {
                    Text("${action.actionType}: ${action.title}")
                    Text(
                        "coherence ${action.coherence} · depth ${action.depthDelta} · love ${action.loveScore} · ${action.investorCount} investors" +
                            if (action.localFundingCandidate) " · local funding candidate" else "",
                        style = MaterialTheme.typography.bodySmall
                    )
                }
            }
            "directory" -> directory.forEach { item ->
                Text(
                    item.displayName + " — " + (item.archetype ?: "Awakening") +
                        " · depth " + item.depth + " · coherence " + item.coherence +
                        if (item.fundingEligible) " · local funding candidate" else "",
                    style = MaterialTheme.typography.bodySmall
                )
            }
            "profile" -> profile?.let {
                Text("BEO: ${it.displayName}")
                Text("Depth: ${it.depth}")
                Text("Coherence: ${it.coherence}")
                Text("Love: ${it.loveScore}")
                Text("Signal: ${it.signalType ?: "SILENCE"}")
                Text("Entropy: ${it.entropy ?: "n/a"} · Negative space: ${it.negativeSpace}")
                Text("BRT phase: ${it.brtPhase ?: "n/a"} · Archetype: ${it.archetype ?: "unclassified"}")
                Text("Genomic: ${it.genomicSignature?.take(12) ?: "n/a"} · Funded units: ${it.fundedUnits}")
                Text("Reflexivity: ${it.reflexivityFlag?.toString() ?: "not assessed"}")
                Text("Funding gate: ${if (it.fundingEligible) "local candidate" else "not yet eligible"}")
                Text("Label: ${it.certificationLabel ?: "none"} (local policy only; not identity verification)")
                if (it.matchNames.isNotEmpty()) {
                    Text("Suggested public connections: " + it.matchNames.joinToString(", "))
                }
            } ?: Text("No BEO found yet.")
        }
    }
}
