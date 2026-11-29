"""Control Apple Music — library first, then the full Apple Music catalog."""
import difflib
import os
import re
import threading
import time

import requests
from .mac import osascript, run as mac_run

_NOW = '''
tell application "Music"
    try
        launch
    end try
    if player state is stopped then return "Nothing is playing."
    set t to current track
    return "Playing " & (name of t as string) & " by " & (artist of t as string)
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
            return playlist wanted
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
        set out to ""
        set i to 0
        repeat with t in tracks of targetPlaylist
            set i to i + 1
            set out to out & i & tab & (name of t as string) & tab & (artist of t as string) & tab & (track number of t as integer) & linefeed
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
    "next": 'tell application "Music" to next track',
    "previous": 'tell application "Music" to previous track',
    "shuffle_on": 'tell application "Music" to set shuffle enabled to true',
    "shuffle_off": 'tell application "Music" to set shuffle enabled to false',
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
    tell application "Music"
        launch
        set hits to {}
        try
            set hits to search library playlist 1 for q only songs
        end try
        if (count of hits) is 0 then return "NO_HITS"
        set pick to missing value
        repeat with t in hits
            if (name of t as string) is wantedName then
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

# Music often starts an album at track 1. Step forward to the song that was asked for.
_LAND_ON = r'''
on namesMatch(have, want)
    ignoring case, white space and punctuation
        if have is want then return true
    end ignoring
    return false
end namesMatch
on run argv
    set wanted to item 1 of argv
    set n to 1
    try
        set n to (item 2 of argv) as integer
    end try
    if n < 1 then set n to 1
    tell application "Music"
        set deadline to (current date) + 8
        repeat while (current date) < deadline
            if player state is playing or player state is paused then exit repeat
            delay 0.25
        end repeat
        try
            set shuffle enabled to false
        end try
        if player state is paused then play
        try
            if my namesMatch(name of current track as string, wanted) then
                set t to current track
                return "Playing " & (name of t as string) & " by " & (artist of t as string)
            end if
        end try
        if n > 1 then
            repeat (n - 1) times
                next track
                delay 0.12
            end repeat
            delay 0.35
            try
                if my namesMatch(name of current track as string, wanted) then
                    set t to current track
                    return "Playing " & (name of t as string) & " by " & (artist of t as string)
                end if
            end try
        end if
        try
            set pl to current playlist
            set total to count of tracks of pl
            if total > 1 and total < 60 then
                set idx to 0
                set i to 0
                repeat with tr in tracks of pl
                    set i to i + 1
                    if my namesMatch(name of tr as string, wanted) then
                        set idx to i
                        exit repeat
                    end if
                end repeat
                if idx > 1 then
                    play (track 1 of pl)
                    delay 0.4
                    repeat (idx - 1) times
                        next track
                        delay 0.12
                    end repeat
                    delay 0.3
                end if
            end if
        end try
        try
            set t to current track
            if my namesMatch(name of t as string, wanted) then
                if player state is paused then play
                return "Playing " & (name of t as string) & " by " & (artist of t as string)
            end if
        end try
        return "WRONG"
    end tell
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


def _land_on(title: str, number: int = 1) -> str:
    ok, text = osascript(_LAND_ON, args=[title or "", str(number or 1)], timeout=25)
    text = (text or "").strip() if ok else ""
    if not text or text == "WRONG":
        _stop_playback()
        return ""
    return text


def _announce(name: str, artist: str = "") -> str:
    name = (name or "").strip()
    artist = (artist or "").strip()
    if name and artist:
        return f"Playing {name} by {artist}."
    if name:
        return f"Playing {name}."
    return ""


def _wait_playing(seconds: float = 6.0, title: str = "") -> str:
    before = _playing_line() if title else ""
    t0 = time.time()
    last = ""
    while time.time() - t0 < seconds:
        last = _playing_line()
        if last:
            if not title:
                return last
            if _titles_match(title, last):
                return last
        elif not title:
            osascript('tell application "Music" to play', timeout=6)
        time.sleep(0.25)
    return last if (not title or (last and _titles_match(title, last))) else ""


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


def _track_score(name: str, artist: str, title: str, want_artist: str) -> int:
    nn, nt = _fold_title(name), _fold_title(title)
    if not nt or not nn:
        return -1
    if len(nt) >= 8 and len(nn) < int(len(nt) * 0.72):
        return -1
    score = -1
    if nn == nt:
        score = 100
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
            score -= 25
    return score


def _score_hit(hit, title: str, artist: str) -> int:
    return _track_score(
        hit.get("trackName") or "",
        hit.get("artistName") or "",
        title,
        artist,
    )


def _itunes_songs(term: str):
    hits = []
    seen = set()
    for country in ("gb", "us"):
        for extra in ({"attribute": "songTerm"}, {}):
            try:
                params = {
                    "term": term,
                    "media": "music",
                    "entity": "song",
                    "limit": 25,
                    "country": country,
                }
                params.update(extra)
                r = requests.get(
                    "https://itunes.apple.com/search",
                    params=params,
                    timeout=10,
                )
                r.raise_for_status()
                batch = r.json().get("results") or []
            except Exception:
                batch = []
            for h in batch:
                tid = h.get("trackId")
                if tid in seen:
                    continue
                seen.add(tid)
                hits.append(h)
        if hits:
            return hits
    return hits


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
    if ok and played.lower().startswith("playing") and _titles_match(name, played):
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


def _play_favourites() -> str:
    missing = "I couldn't find a Favourite Songs playlist in Apple Music."
    last = missing
    for name in _favourite_names():
        last = _play_playlist(name, "Playing your favourite songs in order.", missing)
        if last != missing and "is empty" not in (last or "") and not (last or "").startswith("I couldn't"):
            return last
    return last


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


def known_titles():
    if _SONG_CACHE:
        return list(_SONG_CACHE)
    for plist in _favourite_names():
        ok, text = osascript(_LIST_PLAYLIST, args=[plist], timeout=90)
        if not ok or not text or text == "NO_PLAYLIST":
            continue
        for line in text.splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                _remember_title(parts[1], parts[2] if len(parts) > 2 else "")
        break
    return list(_SONG_CACHE)


def closest_title(phrase: str):
    raw = _strip_playlist_ctx(phrase or "")
    if not raw or raw.lower() in {"my songs", "music", "a song"}:
        return None
    title, artist = _split_song_artist(raw)
    titles = known_titles()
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
    return best


def _stop_playback():
    osascript('tell application "Music" to pause', timeout=6)


def _finish_line(line: str, suffix: str = "") -> str:
    line = (line or "").strip().rstrip(".")
    if not line:
        return ""
    if suffix and suffix.lower() not in line.lower():
        return f"{line}, {suffix}."
    return line + "."


def _confirm_playing(want: str, fallback: str = "", suffix: str = "", stop_on_miss: bool = True) -> str:
    """Return a spoken line only when the track that started is the one we asked for."""
    line = _wait_playing(4, title=want)
    if line and _titles_match(want, line):
        return _finish_line(line, suffix)
    actual = _playing_line()
    if actual and _titles_match(want, actual):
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
        set wantedName to name of chosen as string
        set who to artist of chosen as string
        reveal chosen
        delay 0.35
        set selName to ""
        try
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
    tell application "Music"
        launch
        set hits to {}
        try
            set hits to search library playlist 1 for q only songs
        end try
        if (count of hits) is 0 then return "NO_HITS"
        set pick to missing value
        repeat with t in hits
            if (name of t as string) is wantedName then
                set pick to t
                exit repeat
            end if
        end repeat
        if pick is missing value then return "NO_HITS"
        reveal pick
        delay 0.45
        set selName to ""
        try
            set selName to name of item 1 of selection as string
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


def _best_in_playlist(plist: str, title: str, artist: str):
    ok, text = osascript(_LIST_PLAYLIST, args=[plist], timeout=90)
    if not ok or not text or text in {"NO_PLAYLIST", ""}:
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
    if playing and _titles_match(name, playing) and _current_playlist() == plist:
        return _finish_line(playing, suffix)
    ok, started = osascript(_PLAY_ROW, args=[plist, str(idx)], timeout=30)
    if ok and (started or "").strip() == "REVEALED":
        from . import keys
        try:
            pid = mac_run(["pgrep", "-u", str(os.getuid()), "-x", "Music"],
                          capture_output=True, text=True).stdout.split()
            if len(pid) != 1:
                return "I couldn't identify the Music player."
            keys.tap(36, pid=int(pid[0]))
        except RuntimeError:
            ok = False
    else:
        ok = False
    if not ok:
        who = f"{name} by {art}" if art else name
        return f"I found {who}, but it did not start."
    threading.Thread(target=_repeat_all, daemon=True).start()
    said = _confirm_playing(name, "", suffix, stop_on_miss=False)
    if said:
        return said
    who = f"{name} by {art}" if art else name
    return f"I found {who}, but it did not start."


def _play_in_favourites(title: str, artist: str) -> str:
    if not title:
        return ""
    for plist in _favourite_names():
        said = _play_in_playlist(plist, title, artist, "from your favourite songs")
        if said:
            return said
    return ""


def _selection_is(name: str) -> bool:
    for _ in range(4):
        ok, text = osascript(
            '''
tell application "Music"
    try
        return name of item 1 of selection as string
    end try
    return ""
end tell
''',
            timeout=6,
        )
        if ok and _titles_match(name, (text or "").strip()):
            return True
        time.sleep(0.15)
    return False


def _queue_named(name: str, art: str, prefer_next: bool = True) -> str:
    from . import keys

    who = f"{name} by {art}" if art else name
    if not _selection_is(name):
        return f"I couldn't select {who} in Music."
    result = keys.ask("play-next" if prefer_next else "add-queue", timeout=12)
    if result == "first":
        return f"Added {who} as the first queued song."
    if result == "ok":
        return f"Added {who} to {'Play Next' if prefer_next else 'the queue'}."
    return f"Music didn't accept the queue command for {who}."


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
        delay 0.45
        set selName to ""
        try
            set selName to name of item 1 of selection as string
        end try
        if selName is not wantedName then return "BAD_SELECTION"
        return "REVEALED"
    end tell
end run
''',
        args=[plist, str(idx), name],
        timeout=20,
    )
    return ok and (text or "").strip() == "REVEALED"


def _library_queue_hit(title: str, artist: str):
    ok, text = osascript(_SEARCH_HITS, args=[title], timeout=40)
    if not ok or not (text or "").strip():
        return None
    best_s, found_name, found_art = 77, "", ""
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        name, art = parts[0], parts[1]
        _remember_title(name, art)
        score = _track_score(name, art, title, artist)
        if score > best_s:
            best_s, found_name, found_art = score, name, art
    if not found_name:
        return None
    return found_name, found_art


def _add_to_queue(query: str, prefer_next: bool = True) -> str:
    title, artist = _split_song_artist(query)
    heard = f"{title} by {artist}" if artist else title
    if not title:
        return "I didn't catch a song name."
    lists = []
    current = _current_playlist()
    if _keepable_playlist(current):
        lists.append(current)
    for name in _favourite_names():
        if name not in lists:
            lists.append(name)
    for plist in lists:
        found = _best_in_playlist(plist, title, artist)
        if not found:
            continue
        idx, name, art = found
        if _reveal_for_queue(plist, idx, name):
            return _queue_named(name, art, prefer_next=prefer_next)
    hit = _library_queue_hit(title, artist)
    if hit:
        found_name, found_art = hit
        ok, revealed = osascript(_REVEAL_LIBRARY, args=[found_name, found_name], timeout=30)
        if ok and (revealed or "").strip() == "REVEALED":
            return _queue_named(found_name, found_art, prefer_next=prefer_next)
    hits = _itunes_songs(f"{title} {artist}".strip())
    if artist:
        hits = [hit for hit in hits if _fold_title(artist) in _fold_title(hit.get("artistName") or "")]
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
    return f"I couldn't find {heard}."


def _play_library_search(title: str, artist: str) -> str:
    ok, text = osascript(_SEARCH_HITS, args=[title], timeout=40)
    if not ok or not (text or "").strip():
        return ""
    best_s, best_name, best_num = 77, "", 1
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        name, art = parts[0], parts[1]
        number = 1
        if len(parts) > 2:
            try:
                number = int(parts[2])
            except ValueError:
                number = 1
        _remember_title(name, art)
        score = _track_score(name, art, title, artist)
        if score > best_s:
            best_s, best_name, best_num = score, name, number
    if not best_name:
        return ""
    ok, played = osascript(_PLAY_NAMED, args=[best_name, best_name], timeout=40)
    if not ok or not played or "NO_HITS" in played:
        return ""
    landed = _land_on(best_name, best_num) or played
    return _confirm_playing(best_name, landed)


def _play_search(query: str, kind: str = "song") -> str:
    if kind == "playlist":
        return _play_playlist(query, f"Playing {query}.", f"I couldn't find playlist {query}.")
    title, artist = _split_song_artist(query)
    heard = f"{title} by {artist}" if artist else title
    if not title:
        return "I didn't catch a song name."
    current = _current_playlist()
    favourites = _favourite_names()
    hit = ""
    if _keepable_playlist(current):
        suffix = "from your favourite songs" if current in favourites else ""
        hit = _play_in_playlist(current, title, artist, suffix)
        if hit:
            return hit
    if current not in favourites:
        hit = _play_in_favourites(title, artist)
    if hit:
        return hit
    hit = _play_library_search(title, artist)
    if hit:
        return hit
    found = _catalog_play(heard, title, artist)
    if found and not found.startswith("I couldn't find"):
        return found
    return f"I couldn't find {heard}."


def control_music(action: str, query: str = "") -> str:
    """Control Apple Music: play, pause, next, previous, now_playing, or play a search query."""
    action = (action or "").strip().lower().replace(" ", "_")
    query = (query or "").strip()
    if action in ("now_playing", "status", "what"):
        ok, text = osascript(_NOW)
        return text if ok else f"Music error: {text}"
    if action == "resume" or (action == "play" and not query):
        ok, error = osascript('tell application "Music" to play')
        if not ok:
            return f"Music error: {error}"
        return _wait_playing() or "Music did not start playing."
    if action in ("favourites", "favorites", "favourite_songs", "favorite_songs"):
        return _play_favourites()
    if action in _SIMPLE:
        ok, text = osascript(_SIMPLE[action])
        if not ok:
            return f"Music error: {text}"
        if action in ("pause", "stop"):
            return "Paused."
        ok2, now = osascript(_NOW)
        return now if ok2 else (text or "Done.")
    if action in ("add_to_queue", "queue", "play_next"):
        return _add_to_queue(query, prefer_next=action == "play_next")
    if action in ("play_mix", "play_mood", "play_collection"):
        return _catalog_collection(query or "relaxing chill music")
    if action in ("play_song", "play_artist", "play_album", "play_playlist", "search", "play_search"):
        if not query:
            return control_music("play")
        kind = {
            "play_song": "song",
            "play_artist": "artist",
            "play_album": "album",
            "play_playlist": "playlist",
        }.get(action, "song")
        return _play_search(query, kind)
    if action == "play" and query:
        return _play_search(query, "song")
    return f"Unknown music action {action}."
