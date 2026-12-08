# Third-party components

MediaDock's extension source does not bundle remote scripts or a third-party media engine.

The local helper installs yt-dlp from its official Python package distribution with the `default` dependency group, including `yt-dlp-ejs`, and bundles the Python packages into a local executable when the user runs the platform installer. yt-dlp is licensed under the GNU General Public License v3.0 or later. yt-dlp-ejs is licensed under the Unlicense and bundles MIT/ISC components. Review https://github.com/yt-dlp/yt-dlp and https://github.com/yt-dlp/ejs before redistribution.

Deno is installed separately by the Windows package installer or the user's package manager on other platforms. Deno is distributed under its own license. Review https://deno.com/ before redistribution.

FFmpeg is installed separately by the Windows package installer or the user's package manager on other platforms. FFmpeg build licensing varies with enabled codecs and build options. Review the license and build configuration of the FFmpeg distribution you install.

MediaDock does not redistribute yt-dlp, yt-dlp-ejs, Deno or FFmpeg binaries in this source archive.
