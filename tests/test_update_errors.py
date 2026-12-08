"""Regression tests for update failures and CLI exit codes."""

import os
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import yaml

from fmu.cli import cmd_update
from fmu.core import parse_file
from fmu.specs import execute_specs_file
from fmu.update import update_and_output, update_frontmatter


class TestUpdateErrorHandling(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.invalid_file = Path(self.temp_dir.name) / 'broken.md'
        self.invalid_content = (
            '---\ntitle: Test article\n'
            'summary: Conditions at handoffs: the 48-hour notice\n'
            '---\nArticle body\n'
        )
        self.invalid_file.write_text(self.invalid_content, encoding='utf-8')
        self.valid_file = Path(self.temp_dir.name) / 'valid.md'
        self.valid_content = '---\ntitle: Test article\n---\nArticle body\n'
        self.valid_file.write_text(self.valid_content, encoding='utf-8')
        self.operations = [
            {'type': 'compute', 'formula': '=hash($frontmatter.title, 10)'}
        ]

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, '-m', 'fmu.cli', *args],
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            capture_output=True,
            text=True,
        )

    def write_specs(self):
        specs_file = Path(self.temp_dir.name) / 'shortener.yml'
        specs = {'commands': [
            {
                'command': 'update',
                'description': 'Content Identifier',
                'patterns': [str(self.invalid_file)],
                'name': 'content_id',
                'compute': ['=hash($frontmatter.title, 10)'],
            },
            {
                'command': 'update',
                'description': 'Should not run',
                'patterns': [str(self.valid_file)],
                'name': 'aliases',
                'compute': ['/new-alias'],
            },
        ]}
        specs_file.write_text(yaml.safe_dump(specs), encoding='utf-8')
        return str(specs_file)

    def test_parse_error_is_marked_as_error(self):
        results = update_frontmatter(
            [str(self.invalid_file)], 'content_id', self.operations
        )

        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['error'])
        self.assertFalse(results[0]['changes_made'])
        self.assertIn('Invalid YAML frontmatter', results[0]['reason'])
        self.assertEqual(
            self.invalid_file.read_text(encoding='utf-8'), self.invalid_content
        )

    def test_batch_reports_failure_even_when_another_file_is_updated(self):
        with patch('sys.stdout', new_callable=StringIO) as stdout:
            with patch('sys.stderr', new_callable=StringIO) as stderr:
                failure_count = update_and_output(
                    [str(self.invalid_file), str(self.valid_file)],
                    'content_id', self.operations,
                )

        self.assertEqual(failure_count, 1)
        self.assertIn("Updated 'content_id'", stdout.getvalue())
        self.assertIn("Failed to update 'content_id'", stderr.getvalue())
        self.assertIn('Invalid YAML frontmatter', stderr.getvalue())
        self.assertNotIn('No changes', stdout.getvalue())
        frontmatter, _ = parse_file(str(self.valid_file))
        self.assertEqual(len(frontmatter['content_id']), 10)
        self.assertEqual(
            self.invalid_file.read_text(encoding='utf-8'), self.invalid_content
        )

    def test_cli_update_fails_on_invalid_yaml_even_for_a_missing_field(self):
        for operation in (
            ['--compute', '=hash($frontmatter.title, 10)'],
            ['--remove'],
        ):
            with self.subTest(operation=operation):
                result = self.run_cli(
                    'update', str(self.invalid_file), '--name', 'content_id',
                    *operation,
                )

                self.assertEqual(result.returncode, 1)
                self.assertIn('Invalid YAML frontmatter', result.stderr)
                self.assertNotIn('No changes', result.stdout)
                self.assertEqual(
                    self.invalid_file.read_text(encoding='utf-8'),
                    self.invalid_content,
                )

    def test_cli_update_succeeds_when_value_is_unchanged(self):
        result = self.run_cli(
            'update', str(self.valid_file), '--name', 'title',
            '--compute', '$frontmatter.title',
        )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, '')
        self.assertEqual(
            self.valid_file.read_text(encoding='utf-8'), self.valid_content
        )

    def test_cli_update_succeeds_when_field_is_missing(self):
        result = self.run_cli(
            'update', str(self.valid_file), '--name', 'missing', '--case', 'upper'
        )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, '')
        self.assertIn("No changes to 'missing'", result.stdout)

    def test_save_error_returns_failure(self):
        with patch('fmu.update.open', side_effect=PermissionError('write denied'),
                   create=True):
            with patch('sys.stderr', new_callable=StringIO) as stderr:
                exit_code = cmd_update(
                    [str(self.valid_file)], 'content_id', self.operations
                )

        self.assertEqual(exit_code, 1)
        self.assertIn('Error saving file: write denied', stderr.getvalue())
        self.assertEqual(
            self.valid_file.read_text(encoding='utf-8'), self.valid_content
        )

    def test_specs_records_failure_and_stops_before_next_command(self):
        specs_file = self.write_specs()
        with patch('sys.stdout', new_callable=StringIO) as stdout:
            with patch('sys.stderr', new_callable=StringIO):
                exit_code, stats = execute_specs_file(
                    specs_file, skip_confirmation=True
                )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stats['exit_code'], 1)
        self.assertEqual(stats['failed_commands'], 1)
        self.assertEqual(stats['executed_commands'], 0)
        self.assertNotIn('Executing command 2', stdout.getvalue())
        self.assertNotIn('Command completed successfully', stdout.getvalue())
        self.assertEqual(
            self.valid_file.read_text(encoding='utf-8'), self.valid_content
        )

    def test_cli_execute_propagates_update_failure(self):
        result = self.run_cli('execute', '--yes', self.write_specs())

        self.assertEqual(result.returncode, 1)
        self.assertIn('Invalid YAML frontmatter', result.stderr)
        self.assertIn('Stopping execution due to command failure', result.stdout)
        self.assertNotIn('Executing command 2', result.stdout)
        self.assertEqual(
            self.valid_file.read_text(encoding='utf-8'), self.valid_content
        )


if __name__ == '__main__':
    unittest.main()
