# Verzum live visual prototype — research and design notes

This branch is a research baseline for a screen-only Verzum fishing minigame prototype.

## Hard constraints

- No DLL/code injection, process-memory reading/writing, client modification, kernel driver, Interception driver, or anti-cheat bypass.
- Capture pixels from the visible desktop/game window only.
- Send ordinary keyboard input only after visual detection has been calibrated and validated. SPACE is the only game action required by the currently documented Verzum minigame.
- Keep a visible preview, confidence/status indicator, emergency STOP, and a dry-run mode. Never send input when the detector is uncertain.

## Research audit (29 Dec 2026)

### Candidate projects reviewed

1. https://github.com/hetzpvp/Mt2-Fishbot
   - Useful architecture ideas: MSS/window capture, OpenCV processing, per-window worker separation, diagnostic exports.
   - Not a drop-in for Verzum: its documented minigame detector looks for a cyan panel and a blue fish dot in a circular catch radius, not Verzum's arc + moving indicator + changing target zone.
   - Its source tree includes an Interception wrapper / DLL driver path. This project will not import or reuse that input backend. The repository also documents a process-name disguise option; no such feature will be copied.
2. https://github.com/DownD/MetinFishingCV
   - OpenCV-based fishing project, but the README describes clicking a moving fish inside a circle and its input path uses Arduino. Different mechanic and hardware requirement.
3. https://github.com/vncsms/Metin2FishBot
   - Older pixel/template-matching bot for the older fishing mechanic; hard-coded window positions and a fish template. Not suitable for the Verzum arc minigame.
4. https://github.com/Hiutaky/Metin2-Fishbot
   - Static pixel-coordinate approach tied to a specific resolution/window placement and a different fishing panel. Not suitable as-is.
5. https://github.com/bearkillerPT/metinCV
   - Screen-image/OpenCV automation patterns may be useful, but the public project is mainly farming/dungeon automation and does not provide a matching Verzum arc-minigame detector.
6. https://github.com/wakopik/metin2-farm-bot
   - Screen capture + OpenCV + Win32 input architecture, but it is a metin-stone farming bot, not a fishing minigame implementation.

## Verzum mechanic to implement

Based on the user's supplied gameplay description:
- The minigame appears only after the fishing action; detect its appearance visually.
- A curved/arc track has left and right limits.
- A moving indicator travels left-to-right, then right-to-left, repeatedly at approximately constant speed.
- The target zone changes each round; the smaller inner zone is the higher-success region.
- The indicator can change color, so detection must not depend on one fixed indicator color.
- Press SPACE once when the minigame begins (if required by the observed flow), and press SPACE when the indicator overlaps the target. A second SPACE ends the minigame.

## Detection plan

1. Capture the visible game window using MSS (no process inspection).
2. Let the user define the minigame ROI once using a calibration overlay.
3. Detect the arc geometry and target zone from actual Verzum screenshots; avoid assuming the circular/blue-dot geometry used by other servers.
4. Detect the moving indicator using temporal change/motion within the calibrated arc ROI, combining shape, position continuity, and direction reversal at endpoints rather than fixed color alone.
5. Estimate motion direction and speed from successive frames. Trigger only when the indicator center is inside the calibrated target interval and confidence remains above threshold for consecutive frames.
6. Start with dry-run logging/overlay. Enable SPACE input only after offline replay tests and user confirmation. Add an emergency stop and a conservative timing margin.

## Current status

This branch contains research/design notes only. It is not yet a playable bot. The existing main-branch application remains an offline manual video annotator. A reliable Verzum detector cannot be honestly calibrated from generic Metin2 fishbot code: it needs the actual Verzum recording/screenshots showing the arc, target, indicator and result states. The previously discussed recording should be re-uploaded in this conversation if it is not available in the active workspace.

## Safety and compatibility

Visual automation may still violate a private server's rules or trigger its anti-cheat policy even without injection. The user should check Verzum's rules and test only on an account where they accept that risk.
