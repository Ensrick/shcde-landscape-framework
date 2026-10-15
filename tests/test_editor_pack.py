from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import prepare_sh1de_editor as editor


def fixture(target=False, missing_state=False):
    rows = []
    for command in editor.LABELS:
        icons = " ".join(f'local:PropEx.Sprite{i}="{{StaticResource Fixture{i}}}"'
                         for i in range(1, 5) if not (missing_state and i == 3))
        rows.append(f'<RadioButton Name="{"Target" if target else "Source"}{command}" CommandParameter="{command}" {icons}/>')
    return ('<Grid xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" '
            'xmlns:local="clr-namespace:Fixture">' + "".join(rows) + '</Grid>')


class EditorPackTests(unittest.TestCase):
    def test_source_icons_are_bound_to_audited_target_slots(self):
        rows = editor.bindings(fixture(), fixture(target=True))
        self.assertEqual(len(rows), 7)
        self.assertTrue(all(row["native_element"].startswith("Target") for row in rows))
        self.assertTrue(all(row["icons"] == ["Fixture1", "Fixture2", "Fixture3", "Fixture4"] for row in rows))
        self.assertEqual(next(r for r in rows if r["native_command"] == "MAPPER_OAK")["label"], "Oak")

    def test_missing_icon_state_or_target_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "icon state"):
            editor.bindings(fixture(missing_state=True), fixture(target=True))
        with self.assertRaisesRegex(ValueError, "absent"):
            editor.bindings(fixture(), '<Grid xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"/>')


if __name__ == '__main__':
    unittest.main()
