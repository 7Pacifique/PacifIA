import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.files import find_files_by_exact_name
from tools.music import (
    _get_vlc_playback_state,
    launch_vlc,
    music_pause,
    music_play_file,
    music_resume,
)


class FindFilesByExactNameTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows user-profile search behavior")
    def test_exact_name_search_skips_windows_profile_system_folders(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            music = root / "Music"
            app_data = root / "AppData" / "Local"
            legacy_music = root / "Documents" / "Ma musique"
            music.mkdir()
            app_data.mkdir(parents=True)
            legacy_music.mkdir(parents=True)
            expected = music / "playlist.xspf"
            expected.touch()
            (app_data / "playlist.xspf").touch()
            (legacy_music / "playlist.xspf").touch()

            with patch("tools.files.HOME", root):
                matches = find_files_by_exact_name("playlist", root)

            self.assertEqual(matches, [expected])

    def test_exact_name_search_skips_permission_denied_directories(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            expected = root / "playlist.m3u"

            def walk_with_permission_error(path, onerror):
                onerror(PermissionError(5, "Access denied", str(root / "AppData")))
                yield str(root), [], [expected.name]

            with (
                self.assertLogs("tools.files", level="WARNING"),
                patch("tools.files.os.walk", side_effect=walk_with_permission_error),
            ):
                matches = find_files_by_exact_name("playlist", root)

            self.assertEqual(matches, [expected])

    def test_finds_nested_filename_and_extensionless_stem(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            music_directory = Path(temporary_directory) / "Musique"
            music_directory.mkdir()
            playlist = music_directory / "Ma Playlist.m3u"
            playlist.touch()

            self.assertEqual(
                find_files_by_exact_name("ma playlist", Path(temporary_directory)),
                [playlist],
            )

    def test_returns_all_exact_matches_for_disambiguation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            first = root / "playlist.m3u"
            second = root / "playlist.xspf"
            first.touch()
            second.touch()

            self.assertCountEqual(
                find_files_by_exact_name("playlist", root),
                [first, second],
            )

    def test_music_tool_resolves_a_unique_basename(self):
        playlist = Path(tempfile.gettempdir()) / "Musique" / "ma playlist.m3u"
        with (
            patch("tools.music.find_files_by_exact_name", return_value=[playlist]),
            patch("tools.music._rc_responds", return_value=True),
            patch("tools.music._rc_send", return_value="ok") as send,
        ):
            result = music_play_file("ma playlist")

        self.assertIn(str(playlist), result)
        send.assert_called_once_with(f"add {playlist.as_uri()}")

    def test_music_tool_does_not_guess_between_duplicate_names(self):
        matches = [
            Path("/home/user/Musique/playlist.m3u"),
            Path("/home/user/Telechargements/playlist.xspf"),
        ]
        with (
            patch("tools.music.find_files_by_exact_name", return_value=matches),
            patch("tools.music._rc_send") as send,
        ):
            result = music_play_file("playlist")

        self.assertIn(str(matches[0]), result)
        self.assertIn(str(matches[1]), result)
        send.assert_not_called()

    def test_music_tool_refuses_non_audio_files(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            document = Path(temporary_directory) / "notes.pdf"
            document.touch()
            with patch("tools.music.launch_vlc") as launch:
                result = music_play_file(str(document))

        self.assertIn("n'est pas un fichier audio", result)
        launch.assert_not_called()

    def test_music_tool_filters_non_audio_search_matches(self):
        audio = Path(tempfile.gettempdir()) / "Musique" / "track.mp3"
        document = Path(tempfile.gettempdir()) / "Documents" / "track.pdf"
        with (
            patch("tools.music.find_files_by_exact_name", return_value=[document, audio]),
            patch("tools.music.launch_vlc", return_value="started") as launch,
        ):
            result = music_play_file("track")

        self.assertEqual(result, "started")
        launch.assert_called_once_with(audio)

    def test_launch_uses_quiet_remote_control(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            playlist = Path(temporary_directory) / "playlist.m3u"
            playlist.touch()

            with (
                patch("tools.music._rc_responds", side_effect=[False, True]),
                patch("tools.music._vlc_process_running", return_value=False),
                patch("tools.music.shutil.which", return_value="/usr/bin/vlc"),
                patch("tools.music.subprocess.Popen") as popen,
                patch("tools.music.time.sleep"),
            ):
                popen.return_value.poll.return_value = None
                result = music_play_file(str(playlist))

            self.assertIn(str(playlist), result)
            command = popen.call_args.args[0]
            self.assertEqual(popen.call_args.kwargs["stdin"], subprocess.DEVNULL)
            self.assertIn("--rc-quiet", command)
            self.assertNotIn("--no-one-instance", command)
            self.assertIn(str(playlist), command)

    def test_launch_does_not_duplicate_vlc_without_rc(self):
        with (
            patch("tools.music._rc_responds", return_value=False),
            patch("tools.music._vlc_process_running", return_value=True),
            patch("tools.music.subprocess.Popen") as popen,
        ):
            result = launch_vlc()

        self.assertIn("deja ouvert", result)
        popen.assert_not_called()

    def test_resume_leaves_already_playing_vlc_untouched(self):
        with (
            patch("tools.music._rc_responds", return_value=True),
            patch("tools.music._rc_send", return_value="( state playing )") as send,
        ):
            result = music_resume()

        self.assertIn("deja en cours", result)
        send.assert_called_once_with("status")

    def test_resume_sends_play_only_when_vlc_is_paused(self):
        with (
            patch("tools.music._rc_responds", return_value=True),
            patch(
                "tools.music._rc_send",
                side_effect=["( state paused )", "ok"],
            ) as send,
        ):
            result = music_resume()

        self.assertIn("relancee", result)
        self.assertEqual([call.args[0] for call in send.call_args_list], ["status", "play"])

    def test_pause_does_not_toggle_an_already_paused_vlc(self):
        with (
            patch("tools.music._rc_responds", return_value=True),
            patch("tools.music._rc_send", return_value="( state paused )") as send,
        ):
            result = music_pause()

        self.assertIn("deja en pause", result)
        send.assert_called_once_with("status")

    def test_pause_only_sends_pause_when_vlc_is_playing(self):
        with (
            patch("tools.music._rc_responds", return_value=True),
            patch(
                "tools.music._rc_send",
                side_effect=["( state playing )", "ok"],
            ) as send,
        ):
            result = music_pause()

        self.assertIn("mise en pause", result)
        self.assertEqual([call.args[0] for call in send.call_args_list], ["status", "pause"])


class VlcPlaybackStateTests(unittest.TestCase):
    def test_parses_numeric_vlc_playback_states(self):
        expected_states = {3: "playing", 4: "paused", 5: "stopped"}
        for value, expected in expected_states.items():
            with self.subTest(value=value):
                with (
                patch("tools.music._rc_responds", return_value=True),
                patch("tools.music._rc_send", return_value=f"status change: ( play state: {value} )"),
                ):
                    self.assertEqual(_get_vlc_playback_state(), (expected, None))

    def test_pause_sends_command_for_numeric_playing_state(self):
        with (
            patch("tools.music._rc_responds", return_value=True),
            patch(
                "tools.music._rc_send",
                side_effect=["status change: ( play state: 3 )", "ok"],
            ) as send,
        ):
            result = music_pause()

        self.assertIn("mise en pause", result)
        self.assertEqual([call.args[0] for call in send.call_args_list], ["status", "pause"])

    def test_resume_sends_command_for_numeric_paused_state(self):
        with (
            patch("tools.music._rc_responds", return_value=True),
            patch(
                "tools.music._rc_send",
                side_effect=["status change: ( play state: 4 )", "ok"],
            ) as send,
        ):
            result = music_resume()

        self.assertIn("relancee", result)
        self.assertEqual([call.args[0] for call in send.call_args_list], ["status", "play"])


if __name__ == "__main__":
    unittest.main()
