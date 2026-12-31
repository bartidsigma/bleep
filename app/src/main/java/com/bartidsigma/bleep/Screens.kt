package com.bartidsigma.bleep

import android.content.Intent
import androidx.compose.runtime.rememberCoroutineScope
import kotlinx.coroutines.launch
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.border
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.TextButton
import androidx.compose.runtime.remember
import androidx.core.content.pm.PackageInfoCompat
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage

private data class TabDef(val label: String, val icon: ImageVector)

@Composable
fun BleepApp(vm: BleepViewModel) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    val tabs = listOf(
        TabDef("Teraz", Icons.Filled.PlayArrow),
        TabDef("Playlisty", Icons.AutoMirrored.Filled.List),
        TabDef("Szukaj", Icons.Filled.Search),
        TabDef("Ustawienia", Icons.Filled.Settings)
    )
    Scaffold(
        containerColor = CBg,
        contentColor = CText,
        bottomBar = {
            NavigationBar(containerColor = CCard) {
                tabs.forEachIndexed { i, t ->
                    NavigationBarItem(
                        selected = tab == i,
                        onClick = { tab = i },
                        icon = { Icon(t.icon, contentDescription = t.label) },
                        label = { Text(t.label, fontSize = 11.sp) },
                        colors = NavigationBarItemDefaults.colors(
                            selectedIconColor = Color.Black,
                            selectedTextColor = CLime,
                            indicatorColor = CLime,
                            unselectedIconColor = CMuted,
                            unselectedTextColor = CMuted
                        )
                    )
                }
            }
        }
    ) { pad ->
        Box(Modifier.padding(pad).fillMaxSize()) {
            when (tab) {
                0 -> NowScreen(vm) { tab = 3 }
                1 -> PlaylistsScreen(vm) { tab = 3 }
                2 -> SearchScreen(vm)
                else -> SettingsScreen(vm)
            }
        }
    }
}

// ---------------------------------------------------------------- shared pieces

@Composable
fun Logo() {
    val audio = LocalContext.current.getSystemService(android.media.AudioManager::class.java)
    // "ble" + "ep" with the last letters "censored" by a lime bar: the whole app idea in one word.
    Text(
        buildAnnotatedString {
            append("ble")
            withStyle(SpanStyle(color = Color.Black, background = CLime)) { append("ep") }
        },
        fontSize = 30.sp,
        fontWeight = FontWeight.Black,
        color = Color.White,
        modifier = Modifier.clickable {
            for (action in listOf(android.view.KeyEvent.ACTION_DOWN, android.view.KeyEvent.ACTION_UP)) {
                audio.dispatchMediaKeyEvent(android.view.KeyEvent(action, android.view.KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE))
            }
        }
    )
}

@Composable
fun Header(sub: String) {
    Column(Modifier.padding(start = 20.dp, end = 20.dp, top = 16.dp, bottom = 12.dp)) {
        Logo()
        Text(sub, color = CMuted, fontSize = 13.sp)
    }
}

@Composable
fun InfoCard(text: String, content: @Composable () -> Unit = {}) {
    Card(
        colors = CardDefaults.cardColors(containerColor = CCard, contentColor = CText),
        shape = RoundedCornerShape(18.dp),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(Modifier.padding(16.dp)) {
            Text(text, color = CText, fontSize = 14.sp)
            content()
        }
    }
}

@Composable
fun limeButtonColors() = ButtonDefaults.buttonColors(containerColor = CLime, contentColor = Color.Black)

@Composable
fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = CLime,
    unfocusedBorderColor = CCard2,
    cursorColor = CLime,
    focusedLabelColor = CLime,
    unfocusedLabelColor = CMuted,
    focusedTextColor = Color.White,
    unfocusedTextColor = Color.White
)

@Composable
fun VerdictBadge(r: Report) {
    val (label, color) = when (r.verdict) {
        Verdict.PROFANE -> "BLEEP x${r.hitCount}" to CRed
        Verdict.CLEAN -> "CZYSTE" to CGreen
        Verdict.NO_LYRICS -> "BRAK TEKSTU" to CMuted
        Verdict.INSTRUMENTAL -> "INSTRUMENTAL" to CMuted
        Verdict.ERROR -> "BŁĄD" to CAmber
        Verdict.PENDING -> "SKANUJĘ" to CLime
    }
    Box(
        Modifier
            .clip(RoundedCornerShape(50))
            .background(color.copy(alpha = 0.16f))
            .padding(horizontal = 10.dp, vertical = 5.dp)
    ) {
        Text(label, color = color, fontSize = 11.sp, fontWeight = FontWeight.Bold)
    }
}

private fun highlighted(line: HitLine, censor: Boolean): AnnotatedString = buildAnnotatedString {
    var pos = 0
    for (range in line.ranges) {
        append(line.text.substring(pos, range.first))
        val w = line.text.substring(range.first, range.last + 1)
        withStyle(SpanStyle(color = CRed, fontWeight = FontWeight.Bold)) {
            // mask() keeps the length, so the layout of the line doesn't jump
            append(if (censor) Profanity.mask(w) else w)
        }
        pos = range.last + 1
    }
    append(line.text.substring(pos))
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ReportCard(r: Report, censor: Boolean, expanded: Boolean, onClick: (() -> Unit)? = null) {
    val base = Modifier.fillMaxWidth()
    Card(
        colors = CardDefaults.cardColors(containerColor = CCard, contentColor = CText),
        shape = RoundedCornerShape(18.dp),
        modifier = if (onClick != null) base.clickable { onClick() } else base
    ) {
        Column(Modifier.padding(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                val cover = Modifier.size(56.dp).clip(RoundedCornerShape(10.dp))
                if (r.track.imageUrl != null) {
                    AsyncImage(model = r.track.imageUrl, contentDescription = null, modifier = cover)
                } else {
                    Box(cover.background(CCard2))
                }
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(
                        r.track.title, color = Color.White, fontWeight = FontWeight.Bold,
                        maxLines = 1, overflow = TextOverflow.Ellipsis
                    )
                    Text(
                        r.track.artist, color = CMuted, fontSize = 13.sp,
                        maxLines = 1, overflow = TextOverflow.Ellipsis
                    )
                }
                Spacer(Modifier.width(8.dp))
                VerdictBadge(r)
            }
            if (expanded) {
                Spacer(Modifier.height(12.dp))
                val context = LocalContext.current
                Button(onClick = { playSong(context, r.track) }, colors = limeButtonColors()) {
                    Text("▶  Odtwórz w Spotify", fontWeight = FontWeight.Bold)
                }
                val scope = rememberCoroutineScope()
                var adding by remember(r.track.id) { mutableStateOf(false) }
                OutlinedButton(enabled = !adding, onClick = {
                    adding = true
                    scope.launch {
                        try {
                            val api = SpotifyApi(okhttp3.OkHttpClient(), Prefs(context.applicationContext))
                            val ok = runCatching { api.play(r.track, queue = true) }.getOrDefault(false)
                            val msg = if (ok) "Dodano do kolejki Spotify."
                                else "Sprawdź logowanie, konto Premium i aktywne urządzenie Spotify."
                            android.widget.Toast.makeText(context, msg, android.widget.Toast.LENGTH_LONG).show()
                        } finally { adding = false }
                    }
                }) { Text("+ Dodaj do kolejki Spotify") }
                if (r.verdict == Verdict.PROFANE) {
                    OutlinedButton(onClick = {
                        context.startActivity(Intent(context, LocalActivity::class.java)
                            .putExtra("artist", r.track.artist).putExtra("title", r.track.title)
                            .putExtra("id", r.track.id).putExtra("seconds", r.track.durationSec))
                    }) { Text("Plik AI → jeśli brak, Spotify") }
                }
                Spacer(Modifier.height(10.dp))
                when (r.verdict) {
                    Verdict.PENDING -> Row(verticalAlignment = Alignment.CenterVertically) {
                        CircularProgressIndicator(color = CLime, modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                        Spacer(Modifier.width(10.dp))
                        Text("Pobieram tekst i skanuję...", color = CMuted, fontSize = 13.sp)
                    }
                    Verdict.PROFANE, Verdict.CLEAN -> {
                        if (r.words.isNotEmpty()) {
                            FlowRow(
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                                verticalArrangement = Arrangement.spacedBy(6.dp)
                            ) {
                                r.words.entries.sortedByDescending { it.value }.forEach { (w, c) ->
                                    Box(
                                        Modifier
                                            .clip(RoundedCornerShape(50))
                                            .background(CRed.copy(alpha = 0.16f))
                                            .padding(horizontal = 10.dp, vertical = 4.dp)
                                    ) {
                                        Text(
                                            (if (censor) Profanity.mask(w) else w) + "  x" + c,
                                            color = CRed, fontSize = 12.sp, fontWeight = FontWeight.Bold
                                        )
                                    }
                                }
                            }
                            Spacer(Modifier.height(10.dp))
                            Text("Fragmenty", color = CMuted, fontSize = 12.sp)
                            r.lines.take(10).forEach {
                                Text(
                                    highlighted(it, censor),
                                    color = Color(0xFFCFCFD8), fontSize = 13.sp,
                                    modifier = Modifier.padding(vertical = 2.dp)
                                )
                            }
                            if (r.lines.size > 10) {
                                Text("... i ${r.lines.size - 10} więcej linii", color = CMuted, fontSize = 12.sp)
                            }
                        } else {
                            Text("Nie znaleziono przekleństw z Twojej listy.", color = CGreen, fontSize = 13.sp)
                            if (r.track.explicit) {
                                Spacer(Modifier.height(4.dp))
                                Text(
                                    "Spotify oznacza ten utwór jako explicit, ale w tekście nic z listy nie pasuje.",
                                    color = CAmber, fontSize = 12.sp
                                )
                            }
                        }
                    }
                    Verdict.NO_LYRICS -> {
                        Text("Nie ma tego tekstu w bazie LRCLIB, więc nie mogę go sprawdzić.", color = CMuted, fontSize = 13.sp)
                        if (r.track.explicit) {
                            Spacer(Modifier.height(4.dp))
                            Text("Spotify oznacza ten utwór jako explicit - może zawierać przekleństwa.", color = CAmber, fontSize = 12.sp)
                        }
                    }
                    Verdict.INSTRUMENTAL -> Text("To utwór instrumentalny.", color = CMuted, fontSize = 13.sp)
                    Verdict.ERROR -> Text(r.note ?: "Coś poszło nie tak.", color = CAmber, fontSize = 13.sp)
                }
                if (r.full.isNotEmpty()) {
                    var showFull by remember(r.track.id) { mutableStateOf(false) }
                    TextButton(onClick = { showFull = !showFull }) {
                        Text(if (showFull) "Ukryj cały tekst" else "Pokaż cały tekst", color = CLime, fontWeight = FontWeight.Bold)
                    }
                    if (showFull) {
                        r.full.forEach {
                            if (it.text.isEmpty()) Spacer(Modifier.height(10.dp))
                            else Text(highlighted(it, censor), color = Color(0xFFCFCFD8), fontSize = 14.sp)
                        }
                    }
                }
                if (r.track.explicit && r.verdict == Verdict.PROFANE) {
                    Spacer(Modifier.height(8.dp))
                    Text("Spotify: explicit", color = CAmber, fontSize = 12.sp)
                }
            }
        }
    }
}

// ---------------------------------------------------------------- tab 1: now playing

@Composable
fun NowScreen(vm: BleepViewModel, onSettings: () -> Unit) {
    // Poll Spotify only while this tab is visible: saves battery and API calls.
    LaunchedEffect(vm.loggedIn) { vm.setNowActive(true) }
    DisposableEffect(Unit) { onDispose { vm.setNowActive(false) } }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        Header("Sprawdzam, co aktualnie leci na Spotify")
        Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            CensorCard(vm.prefs)
            if (!vm.loggedIn) {
                InfoCard("Połącz Bleep ze Spotify, żeby sprawdzać utwory na bieżąco. Potrzebny jest Twój Client ID (Ustawienia).") {
                    Spacer(Modifier.height(12.dp))
                    Button(onClick = onSettings, colors = limeButtonColors()) { Text("Przejdź do ustawień") }
                }
                InfoCard("Bez logowania też możesz sprawdzić dowolną piosenkę w zakładce Szukaj.")
            } else {
                val r = vm.now
                if (r != null) {
                    ReportCard(r, vm.censor, expanded = true)
                } else if (vm.nowStatus.isEmpty()) {
                    InfoCard("Łączę się ze Spotify...")
                }
                if (vm.nowStatus.isNotEmpty()) {
                    InfoCard(vm.nowStatus)
                }
                OutlinedButton(onClick = { vm.rescanNow() }) { Text("Skanuj ponownie", color = CLime) }
            }
        }
    }
}

// ---------------------------------------------------------------- tab 2: playlists

@Composable
fun PlaylistsScreen(vm: BleepViewModel, onSettings: () -> Unit) {
    BackHandler(enabled = vm.scanTitle != null) { vm.closeScan() }
    LaunchedEffect(vm.loggedIn) { if (vm.loggedIn) vm.loadPlaylists() }
    if (vm.scanTitle != null) ScanView(vm) else PlaylistList(vm, onSettings)
}

@Composable
fun PlaylistList(vm: BleepViewModel, onSettings: () -> Unit) {
    Column(Modifier.fillMaxSize()) {
        Header("Zeskanuj całą playlistę")
        if (!vm.loggedIn) {
            Column(Modifier.padding(horizontal = 16.dp)) {
                InfoCard("Zaloguj się do Spotify w Ustawieniach, żeby zobaczyć swoje playlisty.") {
                    Spacer(Modifier.height(12.dp))
                    Button(onClick = onSettings, colors = limeButtonColors()) { Text("Przejdź do ustawień") }
                }
            }
            return@Column
        }
        if (vm.playlistsLoading) {
            Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = CLime)
            }
        }
        val err = vm.playlistsError
        if (err != null) {
            Column(Modifier.padding(horizontal = 16.dp)) {
                InfoCard(err) {
                    Spacer(Modifier.height(12.dp))
                    Button(onClick = { vm.loadPlaylists(force = true) }, colors = limeButtonColors()) { Text("Spróbuj ponownie") }
                }
            }
        }
        LazyColumn(
            contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 16.dp, vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            items(vm.playlists, key = { it.id }) { p ->
                Card(
                    colors = CardDefaults.cardColors(containerColor = CCard, contentColor = CText),
                    shape = RoundedCornerShape(16.dp),
                    modifier = Modifier.fillMaxWidth().clickable { vm.openPlaylist(p) }
                ) {
                    Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                        val cover = Modifier.size(52.dp).clip(RoundedCornerShape(10.dp))
                        if (p.imageUrl != null) {
                            AsyncImage(model = p.imageUrl, contentDescription = null, modifier = cover)
                        } else {
                            Box(cover.background(CCard2))
                        }
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text(p.name, color = Color.White, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            if (p.total > 0) Text("${p.total} utworów", color = CMuted, fontSize = 13.sp)
                        }
                        Text("Skanuj", color = CLime, fontWeight = FontWeight.Bold, fontSize = 13.sp)
                    }
                }
            }
        }
    }
}

@Composable
fun ScanView(vm: BleepViewModel) {
    val context = LocalContext.current
    var filter by rememberSaveable { mutableIntStateOf(0) }
    val reports = vm.scanReports
    val profane = reports.count { it.verdict == Verdict.PROFANE }
    val clean = reports.count { it.verdict == Verdict.CLEAN }
    val unknown = reports.count {
        it.verdict == Verdict.NO_LYRICS || it.verdict == Verdict.INSTRUMENTAL || it.verdict == Verdict.ERROR
    }
    var expanded by rememberSaveable { mutableIntStateOf(-1) }

    Column(Modifier.fillMaxSize()) {
        Row(Modifier.padding(start = 8.dp, end = 16.dp, top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = { vm.closeScan() }) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Wróć", tint = Color.White)
            }
            Column {
                Text(vm.scanTitle ?: "", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 20.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    "$profane z przekleństwami  -  $clean czystych  -  $unknown bez tekstu",
                    color = CMuted, fontSize = 12.sp
                )
            }
        }
        if (vm.scanning && reports.isNotEmpty()) {
            LinearProgressIndicator(
                progress = { vm.scanDone.toFloat() / reports.size.coerceAtLeast(1) },
                color = CLime,
                trackColor = CCard2,
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp)
            )
        } else if (vm.scanning) {
            Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = CLime)
            }
        }
        val err = vm.scanError
        if (err != null) {
            Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp)) { InfoCard(err) }
        }
        Row(
            Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            val names = listOf("Wszystkie", "Z przekleństwami", "Czyste", "Bez tekstu")
            names.forEachIndexed { i, n ->
                FilterChip(
                    selected = filter == i,
                    onClick = { filter = i },
                    label = { Text(n) },
                    colors = FilterChipDefaults.filterChipColors(
                        selectedContainerColor = CLime,
                        selectedLabelColor = Color.Black,
                        labelColor = CMuted
                    )
                )
            }
        }
        val visible = reports.withIndex().filter { (_, r) ->
            when (filter) {
                1 -> r.verdict == Verdict.PROFANE
                2 -> r.verdict == Verdict.CLEAN
                3 -> r.verdict == Verdict.NO_LYRICS || r.verdict == Verdict.INSTRUMENTAL || r.verdict == Verdict.ERROR
                else -> true
            }
        }
        LazyColumn(
            contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 16.dp, vertical = 6.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            if (vm.scanTruncated) {
                item { Text("Sprawdzono pierwsze ${BleepViewModel.MAX_TRACKS} utworów.", color = CMuted, fontSize = 12.sp) }
            }
            items(visible, key = { it.index }) { iv ->
                ReportCard(
                    iv.value, vm.censor,
                    expanded = expanded == iv.index,
                    onClick = {
                        if (expanded != iv.index && iv.value.verdict != Verdict.PROFANE && iv.value.verdict != Verdict.PENDING) playSong(context, iv.value.track)
                        expanded = if (expanded == iv.index) -1 else iv.index
                    }
                )
            }
        }
    }
}

// ---------------------------------------------------------------- tab 3: manual search

@Composable
fun SearchScreen(vm: BleepViewModel) {
    val context = LocalContext.current
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        Header("Sprawdź dowolną piosenkę (bez logowania)")
        Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            OutlinedTextField(
                value = vm.sArtist, onValueChange = { vm.onArtistChange(it) },
                label = { Text("Wykonawca") }, singleLine = true,
                colors = fieldColors(), modifier = Modifier.fillMaxWidth()
            )
            OutlinedTextField(
                value = vm.sTitle, onValueChange = { vm.onTitleChange(it) },
                label = { Text("Tytuł") }, singleLine = true,
                colors = fieldColors(), modifier = Modifier.fillMaxWidth()
            )
            Button(onClick = { vm.manualSearch() }, colors = limeButtonColors(), modifier = Modifier.fillMaxWidth()) {
                Text("Sprawdź", fontWeight = FontWeight.Bold)
            }
            val r = vm.manual
            if (r != null) ReportCard(r, vm.censor, expanded = true)
            Text(vm.sugLabel, color = CMuted, fontSize = 13.sp)
            vm.sugReports.forEachIndexed { i, rep ->
                SuggestionRow(rep, selected = vm.sugSelected == i) {
                    vm.pickSuggestion(i)
                    if (rep.verdict != Verdict.PROFANE && rep.verdict != Verdict.PENDING) playSong(context, rep.track)
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

/** One hint: cover, title, artist and the live profanity badge. */
@Composable
fun SuggestionRow(r: Report, selected: Boolean, onClick: () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = if (selected) CCard2 else CCard, contentColor = CText),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier.fillMaxWidth().clickable { onClick() }
    ) {
        Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
            val cover = Modifier.size(48.dp).clip(RoundedCornerShape(8.dp))
            if (r.track.imageUrl != null) {
                AsyncImage(model = r.track.imageUrl, contentDescription = null, modifier = cover)
            } else {
                Box(cover.background(CCard2))
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(r.track.title, color = Color.White, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(r.track.artist, color = CMuted, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Spacer(Modifier.width(8.dp))
            VerdictBadge(r)
        }
    }
}

// ---------------------------------------------------------------- tab 4: settings

@Composable
fun SettingsScreen(vm: BleepViewModel) {
    val ctx = LocalContext.current
    val clipboard = LocalClipboardManager.current
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        Header("Ustawienia")
        Column(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {

            InfoCard("Spotify") {
                Spacer(Modifier.height(8.dp))
                Text(
                    "1. Wejdź na developer.spotify.com/dashboard i utwórz aplikację.\n" +
                        "2. W Redirect URIs dodaj adres poniżej i zaznacz Web API.\n" +
                        "3. Skopiuj Client ID i wklej go tutaj.\n" +
                        "Uwaga: Spotify wymaga Premium u właściciela aplikacji.",
                    color = CMuted, fontSize = 13.sp
                )
                Spacer(Modifier.height(12.dp))
                OutlinedTextField(
                    value = vm.clientId, onValueChange = { vm.updateClientId(it) },
                    label = { Text("Client ID") }, singleLine = true,
                    colors = fieldColors(), modifier = Modifier.fillMaxWidth()
                )
                Spacer(Modifier.height(10.dp))
                Text("Redirect URI", color = CMuted, fontSize = 12.sp)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(SpotifyApi.REDIRECT, color = CLime, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                    OutlinedButton(onClick = { clipboard.setText(AnnotatedString(SpotifyApi.REDIRECT)) }) {
                        Text("Kopiuj", color = CLime)
                    }
                }
                Spacer(Modifier.height(12.dp))
                if (vm.loggedIn) {
                    OutlinedButton(onClick = { vm.logout() }) { Text("Wyloguj", color = CRed) }
                } else {
                    Button(
                        colors = limeButtonColors(),
                        onClick = {
                            val url = vm.loginUrl()
                            if (url != null) ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                        }
                    ) { Text("Zaloguj ze Spotify", fontWeight = FontWeight.Bold) }
                }
                val msg = vm.authMessage
                if (msg != null) {
                    Spacer(Modifier.height(8.dp))
                    Text(msg, color = CAmber, fontSize = 13.sp)
                }
            }

            InfoCard("Kolory i ikona: " + PALETTES[Pal.index].name) {
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    PALETTES.forEachIndexed { i, p ->
                        Box(
                            Modifier
                                .size(44.dp)
                                .clip(CircleShape)
                                .background(p.primary)
                                .border(if (Pal.index == i) 3.dp else 0.dp, if (Pal.index == i) Color.White else p.primary, CircleShape)
                                .clickable { vm.setPalette(i) }
                        )
                    }
                }
                Spacer(Modifier.height(8.dp))
                Text("Ikona na ekranie telefonu zmieni się po chwili.", color = CMuted, fontSize = 12.sp)
            }

            InfoCard("Wykrywanie") {
                Spacer(Modifier.height(8.dp))
                SwitchRow("Uwzględniaj łagodne słowa (damn, cholera, dupa...)", vm.includeMild) { vm.updateIncludeMild(it) }
                SwitchRow("Cenzuruj słowa w wynikach (k****)", vm.censor) { vm.updateCensor(it) }
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = vm.customWords, onValueChange = { vm.updateCustomWords(it) },
                    label = { Text("Własne słowa (jedno w linii)") },
                    supportingText = { Text("Gwiazdka na końcu = dowolne zakończenie, np. kurw*", color = CMuted) },
                    colors = fieldColors(), minLines = 3, modifier = Modifier.fillMaxWidth()
                )
            }

            InfoCard("O aplikacji") {
                Spacer(Modifier.height(6.dp))
                val info = remember { ctx.packageManager.getPackageInfo(ctx.packageName, 0) }
                Text(
                    "Bleep ${info.versionName} (build ${PackageInfoCompat.getLongVersionCode(info)})",
                    color = CLime, fontWeight = FontWeight.Bold
                )
                Spacer(Modifier.height(6.dp))
                Text(
                    "Utwory pochodzą ze Spotify, teksty z LRCLIB (lrclib.net) - darmowej, otwartej bazy. " +
                        "Spotify nie udostępnia tekstów w swoim API, więc niektórych piosenek może brakować.",
                    color = CMuted, fontSize = 13.sp
                )
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun SwitchRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, color = CText, fontSize = 14.sp, modifier = Modifier.weight(1f))
        Switch(
            checked = checked, onCheckedChange = onChange,
            colors = SwitchDefaults.colors(checkedThumbColor = Color.Black, checkedTrackColor = CLime)
        )
    }
}
