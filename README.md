# AVALONian CD Studio

<p align="center">
  <strong>ORGANIZE · DISCOVER · BUILD · MASTER · BURN</strong><br>
  A Windows desktop music library and audio CD workshop, served through your browser.
</p>

<p align="center">
  <img src="assets/cd-studio.png" alt="AVALONian CD Studio catalog, mix sequence, mastering controls, and CD burner" width="100%">
</p>

AVALONian CD Studio brings local music management and physical mix-making into one workflow. Index folders you already own, explore music by artist, album, song, genre, market, and era, assemble a sequenced mix, prepare track audio, then burn and label a standard audio CD.

**Use it if you’re prepared to manage a local Python application, your own media, and an optical drive. Otherwise, the technically simplest instruction is: don’t install it.** For everyone who proceeds anyway, this guide explains what it does and where the sharp edges are.

[Download the Windows release](releases/AVALONian_CD_Studio_v1_0_0.zip?raw=true) · [Browse the source](.)

## What’s inside

| Area | What it does |
| --- | --- |
| **Local music library** | Index one or more folders; browse by album or song; search, sort, audition, and manage artist and album information. The catalog points to your existing files. |
| **Music Discovery** | Search artists, albums, songs, and genres. Browse market-based charts and community playlists, explore by genre and era, and open YouTube Music results. |
| **Video and artist tools** | Find YouTube video links for tracks with the scanner, then collect artists and recordings in the artist library. Online results depend on providers and can change. |
| **Library Audit & Repair Tags** | Find generic or suspect titles, missing artist details, missing source files, possible duplicates, and likely compilation folders. Review metadata candidates and correct tags when you choose; the audit does not silently rename or remove your music. |
| **CD Mixes** | Create mixes and named series, add cover artwork, arrange track order, and inspect the complete song list. Saved mixes can be played, shuffled, and prepared for a disc. |
| **Audio Mastering** | Review track durations, audition audio, set trim ranges, and normalize loudness. Render reviewed changes to managed WAV masters. A master shared by multiple mixes is shared audio, so a committed change affects each mix that uses it. |
| **CD Burning** | Prepare audio-CD PCM, check track count and disc capacity, select a Windows optical drive, and burn with IMAPI2. Track-at-Once supports the standard two-second inter-track gap; Disc-at-Once is experimental. |
| **Print** | Create a PDF jewel-case insert from mix details, track order, and artwork. |

## Music Discovery

Use discovery to move from a musical idea to a library entry and then into a mix. Search by artist, album, song, or genre; browse featured playlists and charts; filter discovery by country or market; and explore music across genres and eras. Open a result at its source, then use the scanner and artist tools to organize what you want to find again.

<p align="center">
  <img src="assets/music-discovery.png" alt="Music Discovery with genre exploration, charts, YouTube Music playlists, and song mixes" width="100%">
</p>

Discovery is an online convenience layer. It depends on network access and third-party pages or feeds, so a result may be unavailable, region-dependent, stale, or different later. It does not make the local catalog or saved mixes depend on YouTube Music.

## First launch

1. On Windows, install Python 3.10 or newer.
2. Download and extract the complete release ZIP.
3. Double-click `START.bat`. On first launch it creates a private `.venv` and installs the listed Python packages. Internet access is needed for setup.
4. The studio opens in your default browser. Keep the launcher window open while using it.

The interface is served by a local web server on your computer. Catalog state, artwork, managed media, and exports are kept in the installation’s `Data/` and `Exports/` folders. Back them up before updating, moving, or removing the installation.

## Make a mix and burn a disc

1. Choose **Add folder…** in the catalog and index your music folders.
2. Browse your library or use **Music Discovery** to explore artists, albums, songs, playlists, charts, or genres.
3. Add tracks to a mix, arrange the burn sequence, save it, and add artwork under **Mix Information**.
4. Open **Audio Mastering** to review durations and listen before setting trims or normalization. Check the proposed result before committing a managed master.
5. Insert a blank CD-R, select the writer, and choose **Track-at-Once · 2 seconds** for a conventional audio CD.
6. Select **Check & Burn CD**. Review the preflight result and confirm the physical recording when prompted.
7. Test the finished disc in the player you intend to use. The application does not independently verify the recorded disc by listening back to it.

## Media, network, and hardware notes

- **Your library is yours to maintain.** Indexing catalogs file paths; it does not make a backup. Keep original music and a separate backup.
- **Metadata repair is review-led.** Online candidates can be incomplete or ambiguous. Confirm titles and artists before writing corrected tags.
- **Mastering is consequential.** A committed master is shared by mixes that reference that audio. Keep a backup if you may want to restore the original.
- **Online discovery is not a stable API contract.** YouTube Music pages, charts, search results, and country availability may change or fail independently of the local studio.
- **Import only audio you have the right to use.** YouTube links are discovery references; any downloading or conversion must follow the rights and terms that apply to the source.
- **CD recording is hardware-dependent.** Windows IMAPI2, drive firmware, disc condition, and media compatibility all matter. A successful preflight is not a guarantee that every drive or player will accept a disc.
- **Audio CDs use 44.1 kHz, 16-bit, stereo PCM.** The application converts supported source formats using FFmpeg tools provided by its dependencies or available on the system. Output capacity depends on the disc and planned track layout.

## Technical overview

The user interface is HTML, CSS, and JavaScript. The local application and media workflow use Python, FFmpeg, Mutagen, yt-dlp, and Windows IMAPI2 for physical recording. The launcher creates an isolated Python environment. The application’s automated tests are in `tests/`; from the extracted source folder, run:

```powershell
python -m unittest discover -s tests
```

## License and use

**No public license is granted.** The repository is published for reference, but publication does not grant permission to use, copy, modify, compile, or redistribute this software. All rights are reserved. Obtain written permission from the copyright holder before any such use.

If you have read this far and intend to proceed, the operating guide above is provided so you know what you are choosing to run. That is not permission.

Copyright © 2026 AVALONian CD Studio. All rights reserved.

<details>
<summary>Search topics</summary>

Windows music library · audio CD burner · mix CD maker · CD burning software · YouTube Music discovery · music genre exploration · music library manager · music collection organizer · music metadata repair · audio tag editor · album artwork · audio mastering · WAV mastering · FFmpeg audio conversion · Windows IMAPI2 · local music catalog · playlist discovery · artist library · CD jewel case insert · Track-at-Once · Disc-at-Once

</details>
