"""Control Apple Music — library first, then the full Apple Music catalog."""
import difflib
import os
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from .mac import osascript, run as mac_run

_NOW = '''
tell application "Music"
    try
        launch
    end try
    if player state is stopped then return "Nothing is playing."
    set t to current track
    set titleAndArtist to (name of t as string) & " by " & (artist of t as string)
    if player state is paused then return "Paused on " & titleAndArtist
    return "Playing " & titleAndArtist
end tell
'''

_AUDIBLE = '''
        try
            set shuffle enabled to false
        end try
'''

# Play the playlist object so Up Next is the rest of the list, not one track.
_FIND_LIST = r'''
on findList(wanted)
    tell application "Music"
        try
            if exists playlist wanted then return playlist wanted
        end try
        repeat with p in playlists
            if (name of p as string) is wanted then return p
        end repeat
    end tell
    return missing value
end findList
'''

_PLAY_PLAYLIST = _FIND_LIST + r'''
on run argv
    set wanted to item 1 of argv
    set tail to item 2 of argv
    tell application "Music"
        launch
        delay 0.4
        set targetPlaylist to my findList(wanted)
        if targetPlaylist is missing value then return "NO_PLAYLIST"
        if (count of tracks of targetPlaylist) is 0 then return "EMPTY"
''' + _AUDIBLE + r'''
        try
            set song repeat to off
        end try
        try
            set view of front browser window to targetPlaylist
        end try
        play targetPlaylist
        delay 0.9
        if player state is paused then play
        if player state is stopped then play targetPlaylist
        delay 0.4
        if player state is playing then
            set t to current track
            return "Playing " & (name of t as string) & " by " & (artist of t as string) & ". " & tail
        end if
        return "Music did not start. Open the Music app once and try again."
    end tell
end run
'''

_PLAY_LIBRARY = r'''
tell application "Music"
    launch
    delay 0.4
''' + _AUDIBLE + r'''
    try
        set song repeat to off
    end try
    try
        play (library playlist 1)
    on error
        try
            play playlist "Library"
        on error
            play
        end try
    end try
    delay 0.8
    if player state is paused then play
    if player state is playing then
        set t to current track
        return "Playing " & (name of t as string) & " by " & (artist of t as string)
    end if
    return "Music did not start. Open the Music app once and try again."
end tell
'''

_LIST_PLAYLIST = _FIND_LIST + r'''
on run argv
    set wantedList to item 1 of argv
    tell application "Music"
        launch
        set targetPlaylist to my findList(wantedList)
        if targetPlaylist is missing value then return "NO_PLAYLIST"
        set trackNames to name of every track of targetPlaylist
        set trackArtists to artist of every track of targetPlaylist
        set trackCount to count of trackNames
        set out to ""
        repeat with i from 1 to trackCount
            set out to out & i & tab & (item i of trackNames as string) & tab & (item i of trackArtists as string) & linefeed
        end repeat
        return out
    end tell
end run
'''

_PLAY_AT_INDEX = _FIND_LIST + r'''
on run argv
    set wantedList to item 1 of argv
    set idx to (item 2 of argv) as integer
    tell application "Music"
        launch
        delay 0.2
        set targetPlaylist to my findList(wantedList)
        if targetPlaylist is missing value then return "NO_PLAYLIST"
        if idx < 1 or idx > (count of tracks of targetPlaylist) then return "NO_HITS"
''' + _AUDIBLE + r'''
        try
            set song repeat to off
        end try
        try
            set view of front browser window to targetPlaylist
        end try
        set chosen to track idx of targetPlaylist
        play chosen
        delay 0.45
        if player state is paused then play
        if player state is playing then
            set t to current track
            return "Playing " & (name of t as string) & " by " & (artist of t as string)
        end if
        return "NO_HITS"
    end tell
end run
'''

_SIMPLE = {
    "pause": 'tell application "Music" to pause',
    "playpause": 'tell application "Music" to playpause',
    "stop": 'tell application "Music" to stop',
    "previous": 'tell application "Music" to previous track',
}

_SEARCH_LIBRARY = r'''
on run argv
    set q to item 1 of argv
    set wantedArtist to item 2 of argv
    tell application "Music"
        launch
        delay 0.3
        set hits to {}
        try
            set hits to search library playlist 1 for q only songs
        end try
        if (count of hits) is 0 then
            try
                set hits to search library playlist 1 for q
            end try
        end if
        if (count of hits) is 0 then return "NO_HITS"
        set pick to item 1 of hits
        if wantedArtist is not "" then
            repeat with t in hits
                if (artist of t as string) contains wantedArtist then
                    set pick to t
                    exit repeat
                end if
            end repeat
        end if
''' + _AUDIBLE + r'''
        play pick
        delay 0.5
        if player state is paused then play
        delay 0.3
        return "Playing " & (name of pick as string) & " by " & (artist of pick as string)
    end tell
end run
'''

_SEARCH_HITS = r'''
on run argv
    set q to item 1 of argv
    tell application "Music"
        launch
        set hits to {}
        try
            set hits to search library playlist 1 for q only songs
        end try
        if (count of hits) is 0 then
            try
                set hits to search library playlist 1 for q
            end try
        end if
        set out to ""
        set i to 0
        repeat with t in hits
            set i to i + 1
            if i > 40 then exit repeat
            set out to out & (name of t as string) & tab & (artist of t as string) & tab & (track number of t as integer) & linefeed
        end repeat
        return out
    end tell
end run
'''

_PLAY_NAMED = r'''
on run argv
    set q to item 1 of argv
    set wantedName to item 2 of argv
    set wantedArtist to item 3 of argv
    tell application "Music"
        launch
        set hits to {}
        try
            set hits to search library playlist 1 for q only songs
        end try
        if (count of hits) is 0 then return "NO_HITS"
        set pick to missing value
        repeat with t in hits
            if (name of t as string) is wantedName and (artist of t as string) is wantedArtist then
                set pick to t
                exit repeat
            end if
        end repeat
        if pick is missing value then return "NO_HITS"
''' + _AUDIBLE + r'''
        play pick
        delay 0.5
        if player state is paused then play
        set t to current track
        return "Playing " & (name of t as string) & " by " & (artist of t as string)
    end tell
end run
'''

_OPEN_CATALOG = r'''
on run argv
    set theUrl to item 1 of argv
    tell application "Music"
        try
            set shuffle enabled to false
        end try
    end tell
    do shell script "/usr/bin/open -g -a Music " & quoted form of theUrl
    return "OPENED"
end run
'''

_MOOD_SEARCH = {
    "relaxing chill music": ["Peaceful Piano", "Chill Hits", "Relaxing Music"],
    "focus study music": ["Focus", "Peaceful Piano", "Study Beats"],
    "workout music": ["Workout", "Power Workout", "Gym Hits"],
    "sleep music": ["Sleep", "Peaceful Piano", "Sleep Sounds"],
}


def _playing_line():
    ok, text = osascript(
        '''
tell application "Music"
    try
        if player state is playing then
            set t to current track
            return "Playing " & (name of t as string) & " by " & (artist of t as string)
        end if
    end try
    return ""
end tell
''',
        timeout=6,
    )
    return (text or "").strip() if ok else ""


def _volume_up():
    """Unmute the Mac only. Never move Music's own volume slider."""
    osascript(
        '''
try
    set vs to get volume settings
    if output muted of vs is true then set volume without output muted
end try
''',
        timeout=4,
    )


def _announce(name: str, artist: str = "") -> str:
    name = (name or "").strip()
    artist = (artist or "").strip()
    if name and artist:
        return f"Playing {name} by {artist}."
    if name:
        return f"Playing {name}."
    return ""


def _wait_playing(seconds: float = 6.0, title: str = "", artist: str = "") -> str:
    t0 = time.time()
    last = ""
    while time.time() - t0 < seconds:
        last = _playing_line()
        if last:
            if not title:
                return last
            if _playing_matches(last, title, artist):
                return last
        elif not title:
            osascript('tell application "Music" to play', timeout=6)
        time.sleep(0.25)
    return last if (not title or (last and _playing_matches(last, title, artist))) else ""


_FAV_CTX = re.compile(
    r"\s+(?:from|in|off|on)\s+(?:my\s+)?(?:favourite|favorite)s?(?:\s+songs)?\s*$",
    re.I,
)
_LIKED_CTX = re.compile(
    r"\s+(?:from|in|off)\s+(?:my\s+)?(?:liked|loved)\s+songs\s*$",
    re.I,
)


def _wants_favourites(query: str) -> bool:
    return bool(_FAV_CTX.search(query or "") or _LIKED_CTX.search(query or ""))


def _strip_playlist_ctx(query: str) -> str:
    q = (query or "").strip()
    q = _FAV_CTX.sub("", q)
    q = _LIKED_CTX.sub("", q)
    return q.strip(" .")


def _split_song_artist(query: str):
    q = _strip_playlist_ctx(query)
    m = re.search(r"^(?P<title>.+?)\s+by\s+(?P<artist>.+)$", q, re.I)
    if m:
        return m.group("title").strip(), m.group("artist").strip()
    return q, ""


def _fold_title(s: str) -> str:
    s = (s or "").lower()
    s = s.replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", "", s)


def _title_words(s: str):
    return [w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in {"the", "a", "an"}]


def _titles_match(want: str, have: str) -> bool:
    w, h = _fold_title(want), _fold_title(have)
    if not w or not h:
        return False
    if w == h or w in h:
        return True
    ww, hw = _title_words(want), _title_words(have)
    return bool(ww) and set(ww) <= set(hw)


def _playing_matches(line: str, title: str, artist: str = "") -> bool:
    if not line.casefold().startswith("playing "):
        return False
    # A title can itself contain "by". Check the artist suffix when known.
    if artist:
        prefix, sep, actual_artist = line[8:].rpartition(" by ")
        return bool(sep and _fold_title(prefix) == _fold_title(title)
                    and _fold_title(actual_artist) == _fold_title(artist))
    actual_title, _, _ = line[8:].rpartition(" by ")
    return bool(actual_title and _fold_title(actual_title) == _fold_title(title))


def _track_score(name: str, artist: str, title: str, want_artist: str) -> int:
    nn, nt = _fold_title(name), _fold_title(title)
    if not nt or not nn:
        return -1
    if len(nt) >= 8 and len(nn) < int(len(nt) * 0.72):
        return -1
    score = -1
    base = re.sub(r"\s*[\[(](?:feat\.?|ft\.?|featuring)\s+[^)\]]+[)\]]\s*$", "", name, flags=re.I)
    if nn == nt:
        score = 100
    elif _fold_title(base) == nt:
        score = 99
    else:
        ratio = difflib.SequenceMatcher(None, nn, nt).ratio()
        q_words, n_words = _title_words(title), _title_words(name)
        extra = max(0, len(n_words) - len(q_words))
        if q_words and set(q_words) <= set(n_words) and extra <= 4:
            score = 94 - extra
        if ratio >= 0.92:
            score = max(score, int(round(ratio * 100)))
    if score < 78:
        return -1
    if want_artist:
        na, wa = _fold_title(artist), _fold_title(want_artist)
        if wa and wa in na:
            score += 40
        elif wa:
            return -1
    return score


def _score_hit(hit, title: str, artist: str) -> int:
    return _track_score(
        hit.get("trackName") or "",
        hit.get("artistName") or "",
        title,
        artist,
    )


def _itunes_songs(term: str):
    def search(country, extra):
        try:
            response = requests.get(
                "https://itunes.apple.com/search",
                params={"term": term, "media": "music", "entity": "song",
                        "limit": 25, "country": country, **extra},
                timeout=(2, 4),
            )
            response.raise_for_status()
            return response.json().get("results") or []
        except (requests.RequestException, ValueError):
            return []

    with ThreadPoolExecutor(max_workers=2) as pool:
        for country in ("gb", "us"):
            exact = pool.submit(search, country, {"attribute": "songTerm"})
            broad = pool.submit(search, country, {})
            hits = {}
            for hit in exact.result() + broad.result():
                hits.setdefault(hit.get("trackId"), hit)
            if hits:
                return list(hits.values())
    return []


# A catalog song is not a library track. Open the album, start it at track 1,
# then skip forward. Deep-linking the song leaves Music paused on a fake track.
_PLAY_ALBUM_TRACK = r'''
on isGhost(nm)
    if nm is "" then return true
    try
        set nm to nm as integer
        return true
    end try
    return false
end isGhost
on run argv
    set theUrl to item 1 of argv
    set n to 1
    try
        set n to (item 2 of argv) as integer
    end try
    if n < 1 then set n to 1
    tell application "Music"
        stop
        delay 0.25
        try
            set shuffle enabled to false
        end try
    end tell
    do shell script "/usr/bin/open -g -a Music " & quoted form of theUrl
    set found to ""
    repeat 18 times
        delay 0.45
        tell application "Music"
            if player state is stopped or player state is paused then play
            try
                set found to name of current track as string
            on error
                set found to ""
            end try
        end tell
        if my isGhost(found) is false then exit repeat
        set found to ""
    end repeat
    if found is "" then return "NOT_PLAYING"
    if n > 1 then
        tell application "Music"
            repeat (n - 1) times
                next track
                delay 0.32
            end repeat
        end tell
        delay 0.45
    end if
    tell application "Music"
        try
            if player state is paused then play
            set t to current track
            return "Playing " & (name of t as string) & " by " & (artist of t as string)
        end try
    end tell
    return "NOT_PLAYING"
end run
'''


def _album_play_url(hit) -> str:
    view = (hit.get("collectionViewUrl") or "").split("?")[0]
    if not view and hit.get("collectionId"):
        view = f"https://music.apple.com/album/{hit['collectionId']}"
    if view.startswith("https://"):
        return "music://" + view[len("https://"):]
    return view


def _catalog_play(query: str, title: str = "", artist: str = "") -> str:
    title = (title or query or "").strip()
    artist = (artist or "").strip()
    term = f"{title} {artist}".strip()
    hits = _itunes_songs(term)
    if not hits and artist:
        hits = _itunes_songs(title)
    if not hits:
        return f"I couldn't find {query} on Apple Music."
    ranked = sorted(hits, key=lambda h: _score_hit(h, title, artist), reverse=True)
    if artist:
        matched = [h for h in ranked if artist.lower() in (h.get("artistName") or "").lower()]
        if matched:
            ranked = matched
    ranked = [h for h in ranked if _score_hit(h, title, artist) >= 78]
    if not ranked:
        return f"I couldn't find {title} on Apple Music."
    # One exact title is enough. Later hits are other people's versions.
    exact = [h for h in ranked if _fold_title(h.get("trackName") or "") == _fold_title(title)]
    pool = exact or ranked
    top = pool[0]
    name = top.get("trackName") or title
    who_artist = top.get("artistName") or ""
    number = int(top.get("trackNumber") or 1)
    url = _album_play_url(top)
    who = f"{name} by {who_artist}" if who_artist else name
    if not url:
        return f"I found {who}, but Apple Music did not start that track."
    ok, played = osascript(_PLAY_ALBUM_TRACK, args=[url, str(number)], timeout=40)
    played = (played or "").strip()
    if ok and played.lower().startswith("playing") and _playing_matches(played, name, who_artist):
        return played
    return f"I found {who}, but Apple Music did not start that track."


_LOCAL_PLAYLISTS = r'''
on run argv
    set needle to item 1 of argv
    tell application "Music"
        launch
        repeat with p in user playlists
            set n to name of p as string
            if n contains needle then
                if (count of tracks of p) > 0 then return n
            end if
        end repeat
    end tell
    return ""
end run
'''


def _local_mood_playlist(query: str) -> str:
    needles = []
    low = query.lower()
    if re.search(r"relax|chill|calm|peace", low):
        needles = ["chill", "relax", "calm", "peace"]
    elif re.search(r"sleep", low):
        needles = ["sleep"]
    elif re.search(r"workout|gym", low):
        needles = ["workout", "gym", "party"]
    elif re.search(r"focus|study", low):
        needles = ["focus", "study"]
    else:
        needles = [query.split()[0]]
    for needle in needles:
        ok, name = osascript(_LOCAL_PLAYLISTS, args=[needle], timeout=12)
        if ok and (name or "").strip():
            return name.strip()
    return ""


def _pick_album(hits):
    scored = []
    for h in hits:
        n = int(h.get("trackCount") or 0)
        if n < 8:
            continue
        name = (h.get("collectionName") or "").lower()
        artist = (h.get("artistName") or "")
        score = n
        if artist.lower() == "various artists":
            score += 40
        if "single" in name or " - ep" in name:
            continue
        scored.append((score, h))
    scored.sort(key=lambda x: -x[0])
    return scored[0][1] if scored else (hits[0] if hits else None)


def _catalog_collection(query: str) -> str:
    """Play a local matching playlist, or a multi-track Apple Music album, in order."""
    local = _local_mood_playlist(query)
    if local:
        return _play_playlist(local, f"Playing {local}.", f"I couldn't open {local}.")
    terms = _MOOD_SEARCH.get(query.lower(), [query])
    top = None
    for term in terms:
        hits = []
        for country in ("gb", "us"):
            try:
                r = requests.get(
                    "https://itunes.apple.com/search",
                    params={
                        "term": term, "media": "music", "entity": "album",
                        "limit": 10, "country": country,
                    },
                    timeout=10,
                )
                r.raise_for_status()
                hits = r.json().get("results") or []
            except Exception:
                hits = []
            if hits:
                break
        top = _pick_album(hits)
        if top:
            break
    if not top:
        return _catalog_play(query)
    collection = top.get("collectionId")
    name = top.get("collectionName") or query
    artist = top.get("artistName") or "Various Artists"
    if not collection:
        return _catalog_play(query)
    url = f"https://music.apple.com/album/id{collection}"
    ok, text = osascript(_OPEN_CATALOG, args=[url], timeout=40)
    osascript('tell application "Music" to play', timeout=8)
    if not ok:
        https = top.get("collectionViewUrl") or url
        mac_run(["open", "-g", "-a", "Music", https], check=False)
        time.sleep(2.0)
        osascript('tell application "Music" to play', timeout=8)
    text = _wait_playing(6)
    threading.Thread(target=_repeat_all, daemon=True).start()
    line = text if (text or "").lower().startswith("playing") else _wait_playing(4)
    if line:
        return f"{line} Playing {name}."
    return f"Apple Music opened {name}, but playback did not start. Hit play in Music."


def _repeat_all():
    time.sleep(1.8)
    osascript(
        '''
tell application "Music"
    try
        set shuffle enabled to false
    end try
    try
        set song repeat to off
    end try
end tell
'''
    )


_FAV_NAMES = ("Favourite Songs", "Favorite Songs", "Loved Songs", "Loved")


def _favourite_names():
    ok, text = osascript(
        '''
tell application "Music"
    set out to {}
    repeat with p in playlists
        set n to name of p as string
        if n is "Favourite Songs" or n is "Favorite Songs" or n is "Loved Songs" or n is "Loved" then
            try
                if (count of tracks of p) > 0 then set end of out to n
            end try
        end if
    end repeat
    set AppleScript's text item delimiters to linefeed
    return out as string
end tell
''',
        timeout=12,
    )
    names = [ln.strip() for ln in (text or "").splitlines() if ln.strip()] if ok else []
    return names or list(_FAV_NAMES)


def _play_playlist(name: str, tail: str, missing: str) -> str:
    ok, text = osascript(_PLAY_PLAYLIST, args=[name, tail], timeout=40)
    _volume_up()
    if not ok:
        return f"Music error: {text}"
    if text == "NO_PLAYLIST":
        return missing
    if text == "EMPTY":
        return f"{name} is empty."
    if (text or "").lower().startswith("playing"):
        threading.Thread(target=_repeat_all, daemon=True).start()
        return text
    line = _wait_playing(5)
    if line:
        threading.Thread(target=_repeat_all, daemon=True).start()
        return f"{line} {tail}".strip()
    return "Music did not start. Open the Music app once and try again."


def _play_library() -> str:
    _volume_up()
    ok, text = osascript(_PLAY_LIBRARY, timeout=40)
    _volume_up()
    if ok and (text or "").lower().startswith("playing"):
        threading.Thread(target=_repeat_all, daemon=True).start()
        return text + ". Playing your songs in order."
    line = _wait_playing(5)
    if line:
        threading.Thread(target=_repeat_all, daemon=True).start()
        return line
    return "I couldn't start your library in Apple Music. Open Music once and try again."


_FIRST_PLAYLIST_TRACK = _FIND_LIST + r'''
on run argv
    set targetPlaylist to my findList(item 1 of argv)
    if targetPlaylist is missing value then return ""
    tell application "Music"
        if (count of tracks of targetPlaylist) is 0 then return ""
        set firstSong to first track of targetPlaylist
        return (name of firstSong as string) & tab & (artist of firstSong as string)
    end tell
end run
'''


def _play_favourites() -> str:
    for playlist in _favourite_names():
        ok, metadata = osascript(_FIRST_PLAYLIST_TRACK, args=[playlist], timeout=12)
        if ok and metadata:
            name, _, artist = metadata.partition("\t")
            suffix = "from your favourite songs"
            # Start the playlist itself so Music builds Up Next in playlist order.
            # A background window can ignore Return on a revealed row.
            started, _ = osascript(_PLAY_PLAYLIST, args=[playlist, ""], timeout=15)
            if started:
                line = _confirm_playing(name, artist, suffix, stop_on_miss=False)
                if line and _current_playlist() == playlist:
                    threading.Thread(target=_repeat_all, daemon=True).start()
                    return line
            return _start_playlist_row(playlist, 1, name, artist, suffix)
    return "I couldn't find any songs in your Favourite Songs playlist."


_SONG_CACHE = []


def _remember_title(name: str, artist: str = ""):
    global _SONG_CACHE
    name = (name or "").strip()
    if not name:
        return
    if name not in _SONG_CACHE:
        _SONG_CACHE.append(name)
    if artist:
        combo = f"{name} by {artist}"
        if combo not in _SONG_CACHE:
            _SONG_CACHE.append(combo)


def closest_title(phrase: str):
    raw = _strip_playlist_ctx(phrase or "")
    if not raw or raw.lower() in {"my songs", "music", "a song"}:
        return None
    title, artist = _split_song_artist(raw)
    titles = list(_SONG_CACHE)
    best, score = None, 89
    for t in titles:
        title_only = re.sub(r"\s+by\s+.+$", "", t, flags=re.I)
        art = ""
        m = re.search(r"\s+by\s+(.+)$", t, re.I)
        if m:
            art = m.group(1)
        s = _track_score(title_only, art, title, artist)
        if s > score:
            best, score = title_only, s
    return f"{best} by {artist}" if best and artist else best


def _stop_playback():
    osascript('tell application "Music" to pause', timeout=6)


def _finish_line(line: str, suffix: str = "") -> str:
    line = (line or "").strip().rstrip(".")
    if not line:
        return ""
    if suffix and suffix.lower() not in line.lower():
        return f"{line}, {suffix}."
    return line + "."


def _confirm_playing(want: str, artist: str = "", suffix: str = "", stop_on_miss: bool = True) -> str:
    """Return a spoken line only when the track that started is the one we asked for."""
    line = _wait_playing(4, title=want, artist=artist)
    if line and _playing_matches(line, want, artist):
        return _finish_line(line, suffix)
    actual = _playing_line()
    if actual and _playing_matches(actual, want, artist):
        return _finish_line(actual, suffix)
    if actual and stop_on_miss:
        _stop_playback()
    return ""


# play track replaces Up Next with that one song. Return on the selected
# playlist row starts it and leaves the rest of the playlist queued.
_PLAY_ROW = _FIND_LIST + r'''
on run argv
    set wantedList to item 1 of argv
    set idx to (item 2 of argv) as integer
    tell application "Music"
        launch
        set targetPlaylist to my findList(wantedList)
        if targetPlaylist is missing value then return "NO_PLAYLIST"
        if idx < 1 or idx > (count of tracks of targetPlaylist) then return "NO_HITS"
        try
            set shuffle enabled to false
        end try
        try
            set song repeat to off
        end try
        try
            set view of front browser window to targetPlaylist
        end try
        set chosen to track idx of targetPlaylist
        if (name of chosen as string) is not (item 3 of argv) or (artist of chosen as string) is not (item 4 of argv) then return "BAD_SELECTION"
        set wantedName to name of chosen as string
        set who to artist of chosen as string
        reveal chosen
        delay 0.35
        set selName to ""
        try
            if (artist of item 1 of selection as string) is not who then return "BAD_SELECTION"
            set selName to name of item 1 of selection as string
        end try
        if selName is not wantedName then return "BAD_SELECTION"
    end tell
    return "REVEALED"
end run
'''

_REVEAL_LIBRARY = r'''
on run argv
    set q to item 1 of argv
    set wantedName to item 2 of argv
    set wantedArtist to item 3 of argv
    tell application "Music"
        launch
        set hits to {}
        try
            set hits to search library playlist 1 for q only songs
        end try
        if (count of hits) is 0 then return "NO_HITS"
        set pick to missing value
        repeat with t in hits
            if (name of t as string) is wantedName and (artist of t as string) is wantedArtist then
                set pick to t
                exit repeat
            end if
        end repeat
        if pick is missing value then return "NO_HITS"
        reveal pick
        delay 0.45
        set selName to ""
        try
            set selectedTrack to item 1 of selection
            if (artist of selectedTrack as string) is not wantedArtist then return "BAD_SELECTION"
            set selName to name of selectedTrack as string
        end try
        if selName is not wantedName then return "BAD_SELECTION"
        return "REVEALED"
    end tell
end run
'''

_WHOLE_LIBRARY = {"library", "music", "songs"}


def _current_playlist() -> str:
    ok, text = osascript(
        '''
tell application "Music"
    try
        if player state is stopped then return ""
        return name of current playlist as string
    end try
    return ""
end tell
''',
        timeout=6,
    )
    return (text or "").strip() if ok else ""


class _FavouritesReadError(RuntimeError):
    """Music failed to read the playlist, so catalog fallback would be speculative."""


def _best_in_playlist(plist: str, title: str, artist: str, *, exact=False):
    ok, text = osascript(_LIST_PLAYLIST, args=[plist], timeout=90)
    if not ok and plist in _FAV_NAMES:
        raise _FavouritesReadError("I couldn't read Favourite Songs in Apple Music. Please try again.")
    if not ok or not text or text == "NO_PLAYLIST":
        return None
    best = None
    best_s = 89
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        try:
            idx = int(parts[0])
        except ValueError:
            continue
        name = parts[1]
        art = parts[2] if len(parts) > 2 else ""
        if exact and _fold_title(title) != _fold_title(name):
            continue
        _remember_title(name, art)
        score = _track_score(name, art, title, artist)
        if score > best_s:
            best_s = score
            best = (idx, name, art)
    return best


def _keepable_playlist(name: str) -> bool:
    return bool(name) and name.lower() not in _WHOLE_LIBRARY


def _play_in_playlist(plist: str, title: str, artist: str, suffix: str) -> str:
    if not _keepable_playlist(plist):
        return ""
    found = _best_in_playlist(plist, title, artist)
    if not found:
        return ""
    idx, name, art = found
    playing = _playing_line()
    if playing and _playing_matches(playing, name, art) and _current_playlist() == plist:
        return _finish_line(playing, suffix)
    return _start_playlist_row(plist, idx, name, art, suffix)


_RESUME_PLAYLIST_TRACK = r'''
on run argv
    tell application "Music"
        if player state is not paused then return "NO_MATCH"
        try
            if (name of current playlist as string) is not (item 1 of argv) then return "NO_MATCH"
            set chosen to current track
            if (name of chosen as string) is not (item 2 of argv) then return "NO_MATCH"
            if (artist of chosen as string) is not (item 3 of argv) then return "NO_MATCH"
        on error
            return "NO_MATCH"
        end try
        play
        return "RESUMED"
    end tell
end run
'''


_PLAY_EXACT_PLAYLIST_TRACK = _FIND_LIST + r'''
on run argv
    set wantedList to item 1 of argv
    set trackIndex to (item 2 of argv) as integer
    tell application "Music"
        set targetPlaylist to my findList(wantedList)
        if targetPlaylist is missing value then return "NO_MATCH"
        if trackIndex < 1 or trackIndex > (count of tracks of targetPlaylist) then return "NO_MATCH"
        set chosen to track trackIndex of targetPlaylist
        if (name of chosen as string) is not (item 3 of argv) then return "NO_MATCH"
        if (artist of chosen as string) is not (item 4 of argv) then return "NO_MATCH"
        play chosen
        return "STARTED"
    end tell
end run
'''


def _start_playlist_row(plist: str, idx: int, name: str, art: str, suffix: str) -> str:
    # Resume a verified paused track in place. Background Return can be ignored,
    # and restarting the row can discard changes the user made to Up Next.
    if art and osascript(_RESUME_PLAYLIST_TRACK, args=[plist, name, art], timeout=6) == (True, "RESUMED"):
        said = _confirm_playing(name, art, suffix, stop_on_miss=False)
        if said:
            return said
        who = f"{name} by {art}"
        return f"I found {who}, but couldn't verify that Music resumed."
    ok, started = osascript(_PLAY_ROW, args=[plist, str(idx), name, art], timeout=30)
    if ok and (started or "").strip() == "REVEALED":
        from . import keys
        try:
            pid = mac_run(["pgrep", "-u", str(os.getuid()), "-x", "Music"],
                          capture_output=True, text=True).stdout.split()
            if len(pid) != 1:
                return "I couldn't identify the Music player."
            keys.tap(36, pid=int(pid[0]))
        except RuntimeError:
            # Music accepts direct AppleScript playback when macOS denies
            # targeted keys. This may replace Up Next, so keep the normal
            # playlist route whenever keyboard control is available.
            ok = osascript(_PLAY_EXACT_PLAYLIST_TRACK, args=[plist, str(idx), name, art],
                           timeout=8) == (True, "STARTED")
    else:
        ok = False
    if not ok:
        who = f"{name} by {art}" if art else name
        return f"I found {who}, but it did not start."
    threading.Thread(target=_repeat_all, daemon=True).start()
    said = _confirm_playing(name, art, suffix, stop_on_miss=False)
    if said:
        return said
    who = f"{name} by {art}" if art else name
    return f"I found {who}, but it did not start."


def _play_in_favourites(title: str, artist: str, favourites) -> str:
    if not title:
        return ""
    for plist in favourites:
        said = _play_in_playlist(plist, title, artist, "from your favourite songs")
        if said:
            return said
    return ""


def _front_app():
    ok, app = osascript(
        'ObjC.import("AppKit"); $.NSWorkspace.sharedWorkspace.frontmostApplication.bundleIdentifier.js',
        language="JavaScript", timeout=3,
    )
    return app if ok else ""


def _queue_failure(who):
    from . import keys

    if not keys.ax_trusted():
        return f"I found {who}, but couldn't queue it. macOS is denying Jarvis Accessibility access."
    if (app := _front_app()) and app != "com.apple.Music":
        return f"Music couldn't queue {who} in the background. Say the same command with Music in front."
    return f"Music didn't accept the queue command for {who}."


def _queue_named(name: str, art: str, prefer_next: bool = True) -> str:
    import json
    from . import keys

    who = f"{name} by {art}" if art else name
    if not art:
        return f"I couldn't verify the artist for {name} in Music."
    result = keys.ask("queue-catalog " + json.dumps([name, None, prefer_next, art]), timeout=25)
    if result == "first":
        return f"Added {who} as the first queued song."
    if result == "ok":
        return f"Added {who} to {'Play Next' if prefer_next else 'the queue'}."
    return _queue_failure(who)


def _reveal_for_queue(plist: str, idx: int, name: str) -> bool:
    ok, text = osascript(
        _FIND_LIST + r'''
on run argv
    set wantedList to item 1 of argv
    set idx to (item 2 of argv) as integer
    set wantedName to item 3 of argv
    tell application "Music"
        set targetPlaylist to my findList(wantedList)
        if targetPlaylist is missing value then return "NO_PLAYLIST"
        try
            set view of front browser window to targetPlaylist
        end try
        set chosen to track idx of targetPlaylist
        reveal chosen
        repeat 4 times
            try
                if (name of item 1 of selection as string) is wantedName then return "REVEALED"
            end try
            delay 0.08
        end repeat
        return "BAD_SELECTION"
    end tell
end run
''',
        args=[plist, str(idx), name],
        timeout=20,
    )
    return ok and (text or "").strip() == "REVEALED"


def _library_queue_hit(title: str, artist: str, *, exact=False):
    ok, text = osascript(_SEARCH_HITS, args=[title], timeout=40)
    if not ok or not (text or "").strip():
        return None
    best_s, found_name, found_art = 77, "", ""
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        name, art = parts[0], parts[1]
        if exact and _fold_title(title) != _fold_title(name):
            continue
        _remember_title(name, art)
        score = _track_score(name, art, title, artist)
        if score > best_s:
            best_s, found_name, found_art = score, name, art
    if not found_name:
        return None
    return found_name, found_art


def _add_to_queue(query: str, prefer_next: bool = True) -> str:
    names = re.split(r",\s*(?:and\s+)?|\s+and\s+", _strip_playlist_ctx(query), flags=re.I)
    names = [name.strip() for name in names if name.strip()]
    if prefer_next or len(names) < 2:
        return _queue_song(query, prefer_next=prefer_next)

    # Check the full title first. Search-only misses can fall back to the list,
    # but a failed queue action for a real title must never queue other tracks.
    whole = _queue_song(query, prefer_next=False, exact=True)
    if whole is not None:
        return whole
    suffix = " from my favourites" if _wants_favourites(query) else ""
    return " ".join(_queue_song(name + suffix, prefer_next=False) for name in names)


def _queue_song(query: str, prefer_next: bool, *, exact=False):
    title, artist = _split_song_artist(query)
    heard = f"{title} by {artist}" if artist else title
    if not title:
        return "I didn't catch a song name."
    from . import keys

    favourites = _favourite_names()
    candidates = ((plist, _best_in_playlist(plist, title, artist, exact=exact)) for plist in favourites)
    found = next(((plist, track) for plist, track in candidates if track), None)
    if not found:
        if _wants_favourites(query):
            return None if exact else f"I couldn't find {heard} in your favourite songs."
        current = _current_playlist()
        if _keepable_playlist(current) and current not in favourites:
            track = _best_in_playlist(current, title, artist, exact=exact)
            if track:
                found = current, track
    if found:
        plist, (idx, name, art) = found
        if not _reveal_for_queue(plist, idx, name) and keys.ask("music-browser", timeout=8) == "ok":
            _reveal_for_queue(plist, idx, name)
        # The row helper also verifies the title and artist independently.
        return _queue_named(name, art, prefer_next=prefer_next)
    hit = _library_queue_hit(title, artist, exact=exact)
    if hit:
        found_name, found_art = hit
        ok, revealed = osascript(_REVEAL_LIBRARY, args=[found_name, found_name, found_art], timeout=30)
        if ok and (revealed or "").strip() == "REVEALED":
            return _queue_named(found_name, found_art, prefer_next=prefer_next)
    hits = _itunes_songs(f"{title} {artist}".strip())
    if artist:
        hits = [hit for hit in hits if _fold_title(artist) in _fold_title(hit.get("artistName") or "")]
    if exact:
        hits = [hit for hit in hits if _fold_title(hit.get("trackName")) == _fold_title(title)]
    if not artist:
        exact_artists = {
            _fold_title(hit.get("artistName")) for hit in hits
            if _fold_title(hit.get("trackName")) == _fold_title(title) and hit.get("artistName")
        }
        if len(exact_artists) > 1:
            return f"I found several songs titled {title}. Which artist?"
    match = max(hits, key=lambda hit: _score_hit(hit, title, artist), default=None)
    if match and _score_hit(match, title, artist) >= 78:
        import json
        from . import keys

        name = match["trackName"]
        who = f"{name} by {match['artistName']}"
        url = _album_play_url(match)
        if url and mac_run(["open", "-g", "-a", "Music", url], timeout=10).returncode == 0:
            cmd = "queue-catalog " + json.dumps([name, match.get("trackNumber"), prefer_next])
            result = keys.ask(cmd, timeout=32)
            if result == "first":
                return f"Added {who} as the first queued song."
            if result == "ok":
                return f"Added {who} to {'Play Next' if prefer_next else 'the queue'}."
        return f"I found {who} on Apple Music, but couldn't confirm it was queued."
    if exact and hit:
        return _queue_failure(f"{found_name} by {found_art}" if found_art else found_name)
    return None if exact else f"I couldn't find {heard}."


def _play_library_search(title: str, artist: str) -> str:
    ok, text = osascript(_SEARCH_HITS, args=[title], timeout=40)
    if not ok or not (text or "").strip():
        return ""
    best_s, best_name, best_artist = 77, "", ""
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        name, art = parts[0], parts[1]
        _remember_title(name, art)
        score = _track_score(name, art, title, artist)
        if score > best_s:
            best_s, best_name, best_artist = score, name, art
    if not best_name:
        return ""
    ok, played = osascript(_PLAY_NAMED, args=[best_name, best_name, best_artist], timeout=40)
    if not ok or not played or "NO_HITS" in played:
        return ""
    return _confirm_playing(best_name, best_artist)


def _play_search(query: str, kind: str = "song") -> str:
    if kind == "playlist":
        return _play_playlist(query, f"Playing {query}.", f"I couldn't find playlist {query}.")
    title, artist = _split_song_artist(query)
    heard = f"{title} by {artist}" if artist else title
    if not title:
        return "I didn't catch a song name."
    if _wants_favourites(query):
        return (_play_in_favourites(title, artist, _favourite_names())
                or f"I couldn't find {heard} in your favourite songs.")
    favourites = _favourite_names()
    hit = _play_in_favourites(title, artist, favourites)
    if hit:
        return hit
    current = _current_playlist()
    if _keepable_playlist(current) and current not in favourites:
        hit = _play_in_playlist(current, title, artist, "")
        if hit:
            return hit
    hit = _play_library_search(title, artist)
    if hit:
        return hit
    found = _catalog_play(heard, title, artist)
    if found and not found.startswith("I couldn't find"):
        return found
    return f"I couldn't find {heard}."


_PLAY_ACTIONS = {
    "play", "resume", "playpause", "favourites", "favorites", "favourite_songs",
    "favorite_songs", "play_mix", "play_mood", "play_collection", "play_song",
    "play_artist", "play_album", "play_playlist", "search", "play_search",
    "add_to_queue", "queue", "play_next", "remove_queue",
}

_MUSIC_WINDOW = """
if application "Music" is running then
    tell application "Music"
        repeat with musicWindow in browser windows
            if visible of musicWindow then return true
        end repeat
    end tell
end if
return false
"""


def _open_music():
    """Open Music's browser in the background before commands that select tracks."""
    if osascript(_MUSIC_WINDOW, timeout=3) == (True, "true"):
        return True
    try:
        opened = mac_run(["open", "-g", "-a", "Music"], timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if opened.returncode:
        return False
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if osascript(_MUSIC_WINDOW, timeout=3) == (True, "true"):
            return True
        time.sleep(0.2)
    return False


def _queue_with_music_in_front(operation, query, **options):
    prior = _front_app()
    if not prior:
        return "I couldn't identify the current app to return to after queuing."
    try:
        if prior != "com.apple.Music":
            opened = mac_run(["open", "-a", "Music"], timeout=5)
            if opened.returncode:
                return "I couldn't bring Music to the front."
            deadline = time.monotonic() + 2
            while _front_app() != "com.apple.Music":
                if time.monotonic() >= deadline:
                    return "I couldn't bring Music to the front."
                time.sleep(0.1)
        return operation(query, **options)
    except (OSError, subprocess.TimeoutExpired):
        return "I couldn't open Music to queue the song."
    finally:
        if prior != "com.apple.Music" and _front_app() == "com.apple.Music":
            try:
                mac_run(["open", "-b", prior], timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass


_MUSIC_TRACK_ROWS = _FIND_LIST + r'''
on run argv
    set needle to item 1 of argv
    set listName to item 2 of argv
    tell application "Music"
        set tracksFound to {}
        if needle is "" then
            try
                set tracksFound to {current track}
            end try
        else
            set sourcePlaylist to library playlist 1
            if listName is not "" then
                set sourcePlaylist to my findList(listName)
                if sourcePlaylist is missing value then return ""
            end if
            set tracksFound to search sourcePlaylist for needle only songs
        end if
        set rows to {}
        repeat with t in tracksFound
            try
                set end of rows to (persistent ID of t as string) & tab & (name of t as string) & tab & (artist of t as string)
            end try
        end repeat
        set AppleScript's text item delimiters to linefeed
        return rows as string
    end tell
end run
'''

_CHANGE_MUSIC_TRACK = _FIND_LIST + r'''
on run argv
    set changeKind to item 1 of argv
    set wantedID to item 2 of argv
    set wantedName to item 3 of argv
    set wantedArtist to item 4 of argv
    set listName to item 5 of argv
    tell application "Music"
        set matches to every track of library playlist 1 whose persistent ID is wantedID
        set chosen to missing value
        if (count of matches) is 1 then
            set chosen to item 1 of matches
        else if listName is not "" and changeKind is not "remove_library" then
            set sourceList to my findList(listName)
            if sourceList is not missing value then
                set matches to every track of sourceList whose persistent ID is wantedID
                if (count of matches) is 1 then set chosen to item 1 of matches
            end if
        else if changeKind is not "remove_library" then
            try
                if (persistent ID of current track as string) is wantedID then set chosen to current track
            end try
        end if
        if chosen is missing value then return "missing"
        if (name of chosen as string) is not wantedName or (artist of chosen as string) is not wantedArtist then return "changed"
        if changeKind is "remove_library" then
            delete chosen
            repeat 5 times
                if (count of (every track of library playlist 1 whose persistent ID is wantedID)) is 0 then return "ok"
                delay 0.15
            end repeat
        else if changeKind is "dislike" or changeKind is "undo_dislike" then
            set wanted to changeKind is "dislike"
            set disliked of chosen to wanted
            if disliked of chosen is wanted then return "ok"
        else
            set wanted to changeKind is "favourite"
            set favorited of chosen to wanted
            if favorited of chosen is wanted then return "ok"
        end if
        return "unverified"
    end tell
end run
'''


_LIBRARY_HAS_ID = r'''
on run argv
    set wantedID to item 1 of argv
    tell application "Music"
        return (count of (every track of library playlist 1 whose persistent ID is wantedID)) > 0
    end tell
end run
'''


def _exact_music_track(name, artist, title, wanted_artist):
    base = re.sub(r"\s*[\[(](?:feat\.?|ft\.?|featuring)\s+[^)\]]+[)\]]\s*$", "", name, flags=re.I)
    return (_fold_title(title) in {_fold_title(name), _fold_title(base)}
            and (not wanted_artist or _fold_title(artist) == _fold_title(wanted_artist)))


def _change_library_track(action, query):
    title, artist = _split_song_artist(query)
    current = title.casefold() in {"", "it", "this song", "this track", "current song", "current track"}
    names = [""] if current or action != "unfavourite" else list(_favourite_names())
    matches = {}
    for source in names:
        ok, rows = osascript(_MUSIC_TRACK_ROWS, args=["" if current else title, source], timeout=8)
        if not ok:
            return "I couldn't read the track from Apple Music."
        for row in rows.splitlines():
            identifier, sep, details = row.partition("\t")
            name, _, art = details.partition("\t")
            if sep and identifier and name and (current or _exact_music_track(name, art, title, artist)):
                matches[identifier] = (name, art, source)
    if not matches:
        if current:
            return "There isn't a current track."
        if action == "remove_library":
            return f"No exact match for {query} remains in your library."
        return f"I couldn't find an exact library match for {query}."
    if len(matches) != 1:
        return f"Several library tracks match {query}. Tell me the exact title and artist."
    identifier, (name, art, source) = next(iter(matches.items()))
    ok, result = osascript(_CHANGE_MUSIC_TRACK, args=[action, identifier, name, art, source], timeout=10)
    suffix = f"{name} by {art}" if art else name
    if not ok or result != "ok":
        if action == "remove_library":
            # Music can finish the deletion after the command returns, even
            # if the original Apple event reported an error. Never delete again.
            if osascript(_LIBRARY_HAS_ID, args=[identifier], timeout=5) == (True, "false"):
                return f"Removed {suffix} from your library."
        return f"Music couldn't confirm the change for {suffix}."
    return {
        "remove_library": f"Removed {suffix} from your library.",
        "unfavourite": f"Removed {suffix} from Favourite Songs.",
        "favourite": f"Added {suffix} to Favourite Songs.",
        "dislike": f"Music will suggest less like {suffix}.",
        "undo_dislike": f"Cleared Suggest Less for {suffix}.",
    }[action]


_PLAYBACK_SETTINGS = {
    "restart_track": ("set player position to 0", "Restarted the song."),
    "repeat_off": ("set song repeat to off", "Repeat is off."),
    "repeat_one": ("set song repeat to one", "Repeating this song."),
    "repeat_all": ("set song repeat to all", "Repeating the queue."),
    "shuffle_on": ("set shuffle enabled to true", "Shuffle is on."),
    "shuffle_off": ("set shuffle enabled to false", "Shuffle is off."),
    "mute": ("set mute to true", "Music muted."),
    "unmute": ("set mute to false", "Music unmuted."),
}


def _music_setting(action, query):
    if action in _PLAYBACK_SETTINGS:
        command, reply = _PLAYBACK_SETTINGS[action]
    else:
        try:
            value = int(query)
        except ValueError:
            return "Give me a whole number for that Music setting."
        if action == "volume":
            value = max(0, min(100, value))
            command, reply = f"set sound volume to {value}", f"Music volume set to {value} percent."
        else:
            position = str(max(0, value))
            if action == "seek_relative":
                position = f"(player position + ({value}))"
            command = f"set player position to (my clampPosition({position}, duration of current track))"
            reply = "Moved to that point in the song."
    script = f'tell application "Music" to {command}'
    if action in {"seek", "seek_relative"}:
        script += """
on clampPosition(positionSeconds, trackLength)
    if positionSeconds < 0 then return 0
    if positionSeconds > trackLength then return trackLength
    return positionSeconds
end clampPosition
"""
    ok, reason = osascript(script, timeout=5)
    return reply if ok else f"Music couldn't apply that setting. {reason}"


def _remove_from_queue(query):
    import json
    from . import keys

    title, artist = _split_song_artist(query)
    if not title or title.casefold() in {"it", "this song", "this track"}:
        return "Which queued song should I remove?"
    result = keys.ask("queue-remove " + json.dumps([title, artist]), timeout=10)
    if result == "ok":
        return f"Removed {query} from the queue."
    if result == "ambiguous":
        return f"Several queued tracks match {query}. Tell me the title and artist."
    if result == "missing":
        return f"I couldn't find {query} in the queue."
    if result == "unavailable" and (app := _front_app()) and app != "com.apple.Music":
        return "Music didn't expose the queue in the background. Say the same command with Music in front."
    return f"Music couldn't confirm that {query} was removed from the queue."


def control_music(action: str, query: str = "", foreground: bool = False) -> str:
    """Control Apple Music: play, pause, next, previous, now_playing, or play a search query."""
    action = (action or "").strip().lower().replace(" ", "_")
    query = (query or "").strip()
    if action not in _PLAY_ACTIONS:
        return _control_music(action, query, foreground)
    window_status = osascript(_MUSIC_WINDOW, timeout=3)
    needs_browser = action != "resume" and not (action == "play" and not query)
    try:
        if needs_browser and window_status != (True, "true") and not _open_music():
            return "I couldn't open the Apple Music window."
        return _control_music(action, query, foreground)
    finally:
        if window_status == (True, "false"):
            # Close the browser Jarvis opened. The Music process keeps playing.
            osascript('if application "Music" is running then tell application "Music" to close every browser window', timeout=3)


def _control_music(action, query, foreground):
    if action in {"remove_library", "unfavourite", "favourite", "dislike", "undo_dislike"}:
        return _change_library_track(action, query)
    if action in _PLAYBACK_SETTINGS or action in {"seek", "seek_relative", "volume"}:
        return _music_setting(action, query)
    if action in ("now_playing", "status", "what"):
        ok, text = osascript(_NOW)
        return text if ok else f"Music error: {text}"
    if action in {"resume", "play", "play_song", "play_artist", "play_album",
                  "play_playlist", "search", "play_search"} and (action == "resume" or not query):
        ok, error = osascript('tell application "Music" to play')
        if not ok:
            return f"Music error: {error}"
        return _wait_playing() or "Music did not start playing."
    if action in ("favourites", "favorites", "favourite_songs", "favorite_songs"):
        return _play_favourites()
    if action == "next":
        # Send the transport action and read its result in the same process.
        script = _NOW.replace('    if player state is stopped', '''
    set previousID to missing value
    try
        set previousID to persistent ID of current track
    end try
    next track
    if previousID is not missing value then
        repeat 15 times
            if player state is stopped then exit repeat
            try
                if persistent ID of current track is not previousID then exit repeat
            end try
            delay 0.1
        end repeat
        if player state is not stopped then
            try
                if persistent ID of current track is previousID then return "Music didn't confirm a track change."
            end try
        end if
    end if
    if player state is stopped''', 1)
        ok, text = osascript(script)
        return text if ok else f"Music error: {text}"
    if action == "pause":
        ok, state = osascript('''tell application "Music"
    pause
    repeat 12 times
        if player state is paused then return "Paused."
        if player state is stopped then return "Music is stopped."
        delay 0.1
    end repeat
    return "Music hasn't paused."
end tell''', timeout=6)
        return state if ok and state else "I couldn't verify that Music paused."
    if action in _SIMPLE:
        ok, text = osascript(_SIMPLE[action])
        if not ok:
            return f"Music error: {text}"
        if action in ("pause", "stop"):
            return "Paused."
        ok2, now = osascript(_NOW)
        return now if ok2 else (text or "Done.")
    if action == "remove_queue":
        return _queue_with_music_in_front(_remove_from_queue, query) if foreground else _remove_from_queue(query)
    if action in ("add_to_queue", "queue", "play_next"):
        try:
            prefer_next = action == "play_next"
            if foreground:
                return _queue_with_music_in_front(_add_to_queue, query, prefer_next=prefer_next)
            return _add_to_queue(query, prefer_next=prefer_next)
        except _FavouritesReadError as error:
            return str(error)
    if action in ("play_mix", "play_mood", "play_collection"):
        return _catalog_collection(query or "relaxing chill music")
    if action in ("play", "play_song", "play_artist", "play_album", "play_playlist", "search", "play_search"):
        kind = {
            "play_song": "song",
            "play_artist": "artist",
            "play_album": "album",
            "play_playlist": "playlist",
        }.get(action, "song")
        try:
            return _play_search(query, kind)
        except _FavouritesReadError as error:
            return str(error)
    return f"Unknown music action {action}."
