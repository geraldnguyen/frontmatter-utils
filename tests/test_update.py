"""
Test update functionality.
"""

import unittest
import tempfile
import os
import shutil
from io import StringIO
from unittest.mock import patch
import sys
import yaml
from fmu.core import parse_file
from fmu.update import (
    transform_case, apply_replace_operation, apply_remove_operation,
    apply_case_transformation, deduplicate_array, update_frontmatter,
    update_and_output, evaluate_formula, apply_compute_operation,
    _resolve_placeholder, _parse_function_call, _execute_function
)
from fmu.cli import cmd_update, main


class TestUpdateFunctionality(unittest.TestCase):
    """Test update functionality."""
    
    def setUp(self):
        """Set up test environment."""
        # Create temporary directory
        self.temp_dir = tempfile.mkdtemp()
        
        # Create test files
        self.test_file1 = os.path.join(self.temp_dir, 'test1.md')
        with open(self.test_file1, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test Document
tags: 
  - python
  - testing
  - python
  - automation
author: John Doe
status: draft
category: programming
---

This is a test document.""")
        
        self.test_file2 = os.path.join(self.temp_dir, 'test2.md')
        with open(self.test_file2, 'w', encoding='utf-8') as f:
            f.write("""---
title: Another Test
tags: 
  - javascript
  - web
category: tutorial
author: jane smith
---

Another test document.""")

    def tearDown(self):
        """Clean up test environment."""
        shutil.rmtree(self.temp_dir)

    def capture_output(self, func, *args, **kwargs):
        """Capture stdout from function call."""
        old_stdout = sys.stdout
        sys.stdout = StringIO()
        try:
            func(*args, **kwargs)
            return sys.stdout.getvalue()
        finally:
            sys.stdout = old_stdout

    def test_transform_case_upper(self):
        """Test uppercase transformation."""
        self.assertEqual(transform_case("hello world", "upper"), "HELLO WORLD")

    def test_transform_case_lower(self):
        """Test lowercase transformation."""
        self.assertEqual(transform_case("HELLO WORLD", "lower"), "hello world")

    def test_transform_case_sentence(self):
        """Test sentence case transformation."""
        self.assertEqual(transform_case("hello world", "Sentence case"), "Hello world")

    def test_transform_case_title(self):
        """Test title case transformation."""
        self.assertEqual(transform_case("hello world", "Title Case"), "Hello World")

    def test_transform_case_title_contractions(self):
        """Test title case transformation with contractions (Version 0.8.0 fix)."""
        # Test the specific bug cases mentioned in the requirements
        self.assertEqual(transform_case("can't", "Title Case"), "Can't")
        self.assertEqual(transform_case("aren't", "Title Case"), "Aren't")
        self.assertEqual(transform_case("don't", "Title Case"), "Don't")
        self.assertEqual(transform_case("won't", "Title Case"), "Won't")
        # Test multiple words with contractions
        self.assertEqual(transform_case("i can't do this", "Title Case"), "I Can't Do This")

    def test_transform_case_snake_case(self):
        """Test snake_case transformation."""
        self.assertEqual(transform_case("Hello World", "snake_case"), "hello_world")
        self.assertEqual(transform_case("HelloWorld", "snake_case"), "hello_world")
        self.assertEqual(transform_case("hello-world", "snake_case"), "hello_world")

    def test_transform_case_kebab_case(self):
        """Test kebab-case transformation."""
        self.assertEqual(transform_case("Hello World", "kebab-case"), "hello-world")
        self.assertEqual(transform_case("HelloWorld", "kebab-case"), "hello-world")
        self.assertEqual(transform_case("hello_world", "kebab-case"), "hello-world")

    def test_transform_case_hashtag(self):
        """Test hashtag transformation."""
        self.assertEqual(transform_case("hello world", "hashtag"), "#HelloWorld")
        self.assertEqual(transform_case("hello-world, again!", "hashtag"), "#HelloWorldAgain")

    def test_apply_replace_operation_string(self):
        """Test replace operation on string."""
        result = apply_replace_operation("hello world", "world", "universe")
        self.assertEqual(result, "hello universe")

    def test_apply_replace_operation_string_case_insensitive(self):
        """Test case insensitive replace operation on string."""
        result = apply_replace_operation("Hello World", "WORLD", "universe", ignore_case=True)
        self.assertEqual(result, "Hello universe")

    def test_apply_replace_operation_string_regex(self):
        """Test regex replace operation on string."""
        result = apply_replace_operation("hello123world", r"\d+", "-", use_regex=True)
        self.assertEqual(result, "hello-world")

    def test_apply_replace_operation_array(self):
        """Test replace operation on array."""
        result = apply_replace_operation(["hello", "world", "test"], "world", "universe")
        self.assertEqual(result, ["hello", "universe", "test"])

    def test_apply_remove_operation_string(self):
        """Test remove operation on string."""
        result = apply_remove_operation("hello", "hello")
        self.assertIsNone(result)
        
        result = apply_remove_operation("hello", "world")
        self.assertEqual(result, "hello")

    def test_apply_remove_operation_array(self):
        """Test remove operation on array."""
        result = apply_remove_operation(["hello", "world", "test"], "world")
        self.assertEqual(result, ["hello", "test"])

    def test_apply_remove_operation_regex(self):
        """Test regex remove operation."""
        result = apply_remove_operation(["hello123", "world456", "test"], r"\d+", use_regex=True)
        self.assertEqual(result, ["test"])

    def test_deduplicate_array(self):
        """Test array deduplication."""
        result = deduplicate_array(["hello", "world", "hello", "test"])
        self.assertEqual(result, ["hello", "world", "test"])

    def test_deduplicate_array_non_array(self):
        """Test deduplication on non-array."""
        result = deduplicate_array("hello")
        self.assertEqual(result, "hello")

    def test_update_frontmatter_case_transformation(self):
        """Test frontmatter case transformation."""
        operations = [{'type': 'case', 'case_type': 'upper'}]
        results = update_frontmatter([self.test_file1], 'title', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'TEST DOCUMENT')

    def test_update_frontmatter_deduplication(self):
        """Test frontmatter deduplication."""
        operations = []
        results = update_frontmatter([self.test_file1], 'tags', operations, True)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        # Should have removed duplicate 'python'
        self.assertIn('python', results[0]['new_value'])
        self.assertEqual(results[0]['new_value'].count('python'), 1)

    def test_update_frontmatter_replace_operation(self):
        """Test frontmatter replace operation."""
        operations = [{
            'type': 'replace',
            'from': 'python',
            'to': 'programming',
            'ignore_case': False,
            'regex': False
        }]
        results = update_frontmatter([self.test_file1], 'tags', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertIn('programming', results[0]['new_value'])
        self.assertNotIn('python', results[0]['new_value'])

    def test_update_frontmatter_remove_operation(self):
        """Test frontmatter remove operation."""
        operations = [{
            'type': 'remove',
            'value': 'python',
            'ignore_case': False,
            'regex': False
        }]
        results = update_frontmatter([self.test_file1], 'tags', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertNotIn('python', results[0]['new_value'])

    def test_update_frontmatter_remove_scalar_field(self):
        """Test removal of scalar field."""
        operations = [{
            'type': 'remove',
            'value': 'draft',
            'ignore_case': False,
            'regex': False
        }]
        results = update_frontmatter([self.test_file1], 'status', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertIsNone(results[0]['new_value'])

    def test_update_frontmatter_multiple_operations(self):
        """Test multiple operations in sequence."""
        operations = [
            {'type': 'case', 'case_type': 'lower'},
            {
                'type': 'replace',
                'from': 'python',
                'to': 'programming',
                'ignore_case': False,
                'regex': False
            }
        ]
        results = update_frontmatter([self.test_file1], 'tags', operations, True)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        # Should have lowercase values and python replaced with programming
        self.assertIn('programming', results[0]['new_value'])
        self.assertIn('testing', results[0]['new_value'])
        self.assertNotIn('python', results[0]['new_value'])

    def test_update_frontmatter_nonexistent_field(self):
        """Test update on nonexistent field."""
        operations = [{'type': 'case', 'case_type': 'upper'}]
        results = update_frontmatter([self.test_file1], 'nonexistent', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertFalse(results[0]['changes_made'])
        self.assertIn("does not exist", results[0]['reason'])

    def test_update_and_output(self):
        """Test update and output function."""
        operations = [{'type': 'case', 'case_type': 'upper'}]
        output = self.capture_output(update_and_output, [self.test_file1], 'title', operations, False)
        
        self.assertIn("Updated 'title'", output)

    def test_cmd_update_case_transformation(self):
        """Test cmd_update with case transformation."""
        operations = [{'type': 'case', 'case_type': 'upper'}]
        output = self.capture_output(cmd_update, [self.test_file1], 'title', operations, False)
        
        self.assertIn("Updated 'title'", output)

    def test_cmd_update_no_changes(self):
        """Test cmd_update when no changes are made."""
        operations = [{'type': 'case', 'case_type': 'upper'}]
        output = self.capture_output(cmd_update, [self.test_file1], 'nonexistent', operations, False)
        
        self.assertIn("No changes to 'nonexistent'", output)

    def test_main_update_basic(self):
        """Test main function with basic update command."""
        # Create a temporary test file
        test_file = os.path.join(self.temp_dir, 'cli_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: test document
---

Content here.""")
        
        try:
            with patch('sys.argv', ['fmu', 'update', test_file, '--name', 'title', '--case', 'upper']):
                output = self.capture_output(main)
            self.assertIn("Updated 'title'", output)
        finally:
            if os.path.exists(test_file):
                os.remove(test_file)

    def test_main_update_no_operations(self):
        """Test main function with update command but no operations."""
        # Create a temporary test file
        test_file = os.path.join(self.temp_dir, 'cli_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: test document
---

Content here.""")
        
        try:
            with patch('sys.argv', ['fmu', 'update', test_file, '--name', 'title', '--deduplication', 'false']):
                with self.assertRaises(SystemExit):
                    main()
        finally:
            if os.path.exists(test_file):
                os.remove(test_file)

    def test_main_update_deduplication_only(self):
        """Test main function with deduplication as the only operation (Version 0.8.0 fix)."""
        # Create a temporary test file with duplicates
        test_file = os.path.join(self.temp_dir, 'test_dedup.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
tags: ["tag1", "tag2", "tag1", "tag3", "tag2"]
---

Content here.""")
        
        try:
            # This should succeed (not raise SystemExit) in Version 0.8.0
            with patch('sys.argv', ['fmu', 'update', test_file, '--name', 'tags', '--deduplication', 'true']):
                output = self.capture_output(main)
            self.assertIn("Updated 'tags'", output)
        except SystemExit:
            self.fail("main() raised SystemExit when deduplication should be a valid operation")
        finally:
            if os.path.exists(test_file):
                os.remove(test_file)

    def test_main_update_hashtag_case(self):
        """Test CLI update command with hashtag case transformation."""
        test_file = os.path.join(self.temp_dir, 'test_hashtag.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: hello world
---

Content here.""")

        try:
            with patch('sys.argv', ['fmu', 'update', test_file, '--name', 'title', '--case', 'hashtag']):
                output = self.capture_output(main)
            self.assertIn("Updated 'title'", output)
            with open(test_file, 'r', encoding='utf-8') as f:
                content = f.read()
            frontmatter_part = content.split('---\n', 2)[1]
            parsed = yaml.safe_load(frontmatter_part)
            self.assertEqual(parsed['title'], '#HelloWorld')
        finally:
            if os.path.exists(test_file):
                os.remove(test_file)

    # Version 0.12.0 tests: --compute functionality
    
    def test_resolve_placeholder_filename(self):
        """Test resolving $filename placeholder."""
        result = _resolve_placeholder('$filename', '/path/to/test.md', {}, '')
        self.assertEqual(result, 'test.md')
    
    def test_resolve_placeholder_filepath(self):
        """Test resolving $filepath placeholder."""
        result = _resolve_placeholder('$filepath', '/path/to/test.md', {}, '')
        self.assertEqual(result, '/path/to/test.md')

    @patch.dict(os.environ, {'FMU_TEST_ENV': 'env-value'}, clear=False)
    def test_resolve_placeholder_env_dot(self):
        """Test resolving $env.NAME placeholder."""
        result = _resolve_placeholder('$env.FMU_TEST_ENV', '/path/to/test.md', {}, '')
        self.assertEqual(result, 'env-value')

    @patch.dict(os.environ, {'FMU_TEST_ENV': 'env-value'}, clear=False)
    def test_evaluate_formula_env_bracket(self):
        """Test evaluating $env[NAME] placeholder."""
        result = evaluate_formula('$env[FMU_TEST_ENV]', '/path/to/test.md', {}, '')
        self.assertEqual(result, 'env-value')
    
    def test_resolve_placeholder_content(self):
        """Test resolving $content placeholder."""
        result = _resolve_placeholder('$content', '/path/to/test.md', {}, 'Test content')
        self.assertEqual(result, 'Test content')
    
    def test_resolve_placeholder_frontmatter_scalar(self):
        """Test resolving $frontmatter.name placeholder for scalar value."""
        frontmatter = {'title': 'Test Title'}
        result = _resolve_placeholder('$frontmatter.title', '/path/to/test.md', frontmatter, '')
        self.assertEqual(result, 'Test Title')
    
    def test_resolve_placeholder_frontmatter_array(self):
        """Test resolving $frontmatter.name placeholder for array value."""
        frontmatter = {'tags': ['tag1', 'tag2']}
        result = _resolve_placeholder('$frontmatter.tags', '/path/to/test.md', frontmatter, '')
        self.assertEqual(result, ['tag1', 'tag2'])
    
    def test_resolve_placeholder_frontmatter_array_index(self):
        """Test resolving $frontmatter.name[index] placeholder."""
        frontmatter = {'tags': ['tag1', 'tag2', 'tag3']}
        result = _resolve_placeholder('$frontmatter.tags[1]', '/path/to/test.md', frontmatter, '')
        self.assertEqual(result, 'tag2')
    
    def test_parse_function_call_now(self):
        """Test parsing now() function call."""
        func_name, params = _parse_function_call('=now()')
        self.assertEqual(func_name, 'now')
        self.assertEqual(params, [])
    
    def test_parse_function_call_list(self):
        """Test parsing list() function call."""
        func_name, params = _parse_function_call('=list()')
        self.assertEqual(func_name, 'list')
        self.assertEqual(params, [])
    
    def test_parse_function_call_hash(self):
        """Test parsing hash() function call."""
        func_name, params = _parse_function_call('=hash($frontmatter.url, 10)')
        self.assertEqual(func_name, 'hash')
        self.assertEqual(len(params), 2)
        self.assertEqual(params[0], '$frontmatter.url')
        self.assertEqual(params[1], '10')
    
    def test_parse_function_call_concat(self):
        """Test parsing concat() function call."""
        func_name, params = _parse_function_call('=concat(/post/, $frontmatter.id)')
        self.assertEqual(func_name, 'concat')
        self.assertEqual(len(params), 2)
        self.assertEqual(params[0], '/post/')
        self.assertEqual(params[1], '$frontmatter.id')

    def test_parse_function_call_concat_with_newline_escape(self):
        """Test parsing concat() with quoted newline escape sequence."""
        func_name, params = _parse_function_call("=concat('a', '\\n', 'b')")
        self.assertEqual(func_name, 'concat')
        self.assertEqual(len(params), 3)
        self.assertEqual(params[0], 'a')
        self.assertEqual(params[1], '\n')
        self.assertEqual(params[2], 'b')
    
    def test_execute_function_now(self):
        """Test executing now() function."""
        result = _execute_function('now', [])
        # Check format: YYYY-MM-DDTHH:MM:SSZ
        import re
        pattern = r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$'
        self.assertIsNotNone(re.match(pattern, result))
    
    def test_execute_function_list(self):
        """Test executing list() function."""
        result = _execute_function('list', [])
        self.assertEqual(result, [])
    
    def test_execute_function_hash(self):
        """Test executing hash() function."""
        result = _execute_function('hash', ['/post/original/a-book-title', 10])
        self.assertEqual(len(result), 10)
        # Hash should be deterministic
        result2 = _execute_function('hash', ['/post/original/a-book-title', 10])
        self.assertEqual(result, result2)
    
    def test_execute_function_concat(self):
        """Test executing concat() function."""
        result = _execute_function('concat', ['/post/', 'abc123'])
        self.assertEqual(result, '/post/abc123')

    def test_execute_function_concat_with_newline(self):
        """Test concat() keeps newline character instead of escaped text."""
        result = _execute_function('concat', ['a', '\n', 'b'])
        self.assertEqual(result, 'a\nb')
    
    def test_evaluate_formula_literal(self):
        """Test evaluating literal formula."""
        result = evaluate_formula('2', '/path/to/test.md', {}, '')
        self.assertEqual(result, '2')
        
        result = evaluate_formula('2nd', '/path/to/test.md', {}, '')
        self.assertEqual(result, '2nd')
    
    def test_evaluate_formula_placeholder(self):
        """Test evaluating placeholder formula."""
        frontmatter = {'url': '/original/path'}
        result = evaluate_formula('$frontmatter.url', '/path/to/test.md', frontmatter, '')
        self.assertEqual(result, '/original/path')
    
    def test_evaluate_formula_function(self):
        """Test evaluating function formula."""
        result = evaluate_formula('=list()', '/path/to/test.md', {}, '')
        self.assertEqual(result, [])
    
    def test_evaluate_formula_function_with_placeholder(self):
        """Test evaluating function formula with placeholder parameters."""
        frontmatter = {'content_id': 'abc123'}
        result = evaluate_formula('=concat(/post/, $frontmatter.content_id)', '/path/to/test.md', frontmatter, '')
        self.assertEqual(result, '/post/abc123')
    
    def test_apply_compute_operation_create_field(self):
        """Test compute operation creating a new field."""
        frontmatter = {'title': 'Test'}
        frontmatter, changed = apply_compute_operation(frontmatter, 'edition', '1', '/path/to/test.md', '')
        
        self.assertTrue(changed)
        self.assertEqual(frontmatter['edition'], '1')
    
    def test_apply_compute_operation_update_scalar(self):
        """Test compute operation updating a scalar field."""
        frontmatter = {'edition': '1'}
        frontmatter, changed = apply_compute_operation(frontmatter, 'edition', '2', '/path/to/test.md', '')
        
        self.assertTrue(changed)
        self.assertEqual(frontmatter['edition'], '2')
    
    def test_apply_compute_operation_append_to_list(self):
        """Test compute operation appending to a list field."""
        frontmatter = {'aliases': ['/old-alias', '/newer-alias']}
        frontmatter, changed = apply_compute_operation(frontmatter, 'aliases', '/newest-alias', '/path/to/test.md', '')
        
        self.assertTrue(changed)
        self.assertEqual(len(frontmatter['aliases']), 3)
        self.assertIn('/newest-alias', frontmatter['aliases'])
    
    def test_update_frontmatter_with_compute_literal(self):
        """Test update with compute operation using literal value."""
        # Create test file
        test_file = os.path.join(self.temp_dir, 'compute_test1.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
---

Content.""")
        
        operations = [{'type': 'compute', 'formula': '1'}]
        results = update_frontmatter([test_file], 'edition', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], '1')
    
    def test_update_frontmatter_with_compute_function_now(self):
        """Test update with compute operation using now() function."""
        # Create test file
        test_file = os.path.join(self.temp_dir, 'compute_test2.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
---

Content.""")
        
        operations = [{'type': 'compute', 'formula': '=now()'}]
        results = update_frontmatter([test_file], 'last_update', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        # Check that it's a valid timestamp
        import re
        pattern = r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$'
        self.assertIsNotNone(re.match(pattern, results[0]['new_value']))
    
    def test_update_frontmatter_with_compute_function_list(self):
        """Test update with compute operation using list() function."""
        # Create test file
        test_file = os.path.join(self.temp_dir, 'compute_test3.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
---

Content.""")
        
        operations = [{'type': 'compute', 'formula': '=list()'}]
        results = update_frontmatter([test_file], 'aliases', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], [])
    
    def test_update_frontmatter_with_compute_function_hash(self):
        """Test update with compute operation using hash() function."""
        # Create test file
        test_file = os.path.join(self.temp_dir, 'compute_test4.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
url: /post/original/a-book-title
---

Content.""")
        
        operations = [{'type': 'compute', 'formula': '=hash($frontmatter.url, 10)'}]
        results = update_frontmatter([test_file], 'content_id', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(len(results[0]['new_value']), 10)
    
    def test_update_frontmatter_with_compute_function_concat(self):
        """Test update with compute operation using concat() function."""
        # Create test file
        test_file = os.path.join(self.temp_dir, 'compute_test5.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
content_id: abc123
aliases: []
---

Content.""")
        
        operations = [{'type': 'compute', 'formula': '=concat(/post/, $frontmatter.content_id)'}]
        results = update_frontmatter([test_file], 'aliases', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertIn('/post/abc123', results[0]['new_value'])
    
    def test_update_frontmatter_with_multiple_compute(self):
        """Test update with multiple compute operations (Example 3 from spec)."""
        # Create test file
        test_file = os.path.join(self.temp_dir, 'compute_test6.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: a book title
url: /post/original/a-book-title
---

Content.""")
        
        # Step 1: Create empty aliases
        operations = [{'type': 'compute', 'formula': '=list()'}]
        results = update_frontmatter([test_file], 'aliases', operations, False)
        self.assertTrue(results[0]['changes_made'])
        
        # Step 2: Create content_id from hash
        operations = [{'type': 'compute', 'formula': '=hash($frontmatter.url, 10)'}]
        results = update_frontmatter([test_file], 'content_id', operations, False)
        self.assertTrue(results[0]['changes_made'])
        
        # Step 3: Add alias using concat
        operations = [{'type': 'compute', 'formula': '=concat(/post/, $frontmatter.content_id)'}]
        results = update_frontmatter([test_file], 'aliases', operations, False)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(len(results[0]['new_value']), 1)
    
    def test_main_update_with_compute(self):
        """Test main function with compute operation via CLI."""
        # Create a temporary test file
        test_file = os.path.join(self.temp_dir, 'compute_cli.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test Document
edition: 1
---

Content here.""")
        
        try:
            with patch('sys.argv', ['fmu', 'update', test_file, '--name', 'edition', '--compute', '2']):
                output = self.capture_output(main)
            self.assertIn("Updated 'edition'", output)
            
            # Verify the file was updated
            with open(test_file, 'r', encoding='utf-8') as f:
                content = f.read()
                self.assertIn('edition: \'2\'', content)
        finally:
            if os.path.exists(test_file):
                os.remove(test_file)
    
    # Version 0.13.0 tests: slice function
    
    def test_execute_function_slice_start_only(self):
        """Test executing slice() function with start parameter only."""
        test_list = ['a', 'b', 'c', 'd', 'e']
        result = _execute_function('slice', [test_list, '2'])
        self.assertEqual(result, ['c', 'd', 'e'])
    
    def test_execute_function_slice_start_negative(self):
        """Test executing slice() function with negative start."""
        test_list = ['a', 'b', 'c', 'd', 'e']
        result = _execute_function('slice', [test_list, '-2'])
        self.assertEqual(result, ['d', 'e'])
    
    def test_execute_function_slice_start_stop(self):
        """Test executing slice() function with start and stop parameters."""
        test_list = ['a', 'b', 'c', 'd', 'e']
        result = _execute_function('slice', [test_list, '1', '4'])
        self.assertEqual(result, ['b', 'c', 'd'])
    
    def test_execute_function_slice_start_stop_negative(self):
        """Test executing slice() function with negative stop."""
        test_list = ['a', 'b', 'c', 'd', 'e']
        result = _execute_function('slice', [test_list, '0', '-1'])
        self.assertEqual(result, ['a', 'b', 'c', 'd'])
    
    def test_execute_function_slice_start_stop_step(self):
        """Test executing slice() function with start, stop, and step."""
        test_list = ['a', 'b', 'c', 'd', 'e', 'f', 'g']
        result = _execute_function('slice', [test_list, '0', '7', '2'])
        self.assertEqual(result, ['a', 'c', 'e', 'g'])
    
    def test_execute_function_slice_negative_step(self):
        """Test executing slice() function with negative step (reverse)."""
        test_list = ['a', 'b', 'c', 'd', 'e']
        result = _execute_function('slice', [test_list, '4', '0', '-1'])
        self.assertEqual(result, ['e', 'd', 'c', 'b'])
    
    def test_execute_function_slice_last_element(self):
        """Test executing slice() function to get last element (from spec example)."""
        test_list = ['/old-alias', '/newest-alias']
        result = _execute_function('slice', [test_list, '-1'])
        self.assertEqual(result, ['/newest-alias'])
    
    def test_execute_function_slice_all_negative_indices(self):
        """Test executing slice() function with all negative indices."""
        test_list = ['a', 'b', 'c', 'd', 'e']
        result = _execute_function('slice', [test_list, '-4', '-1'])
        self.assertEqual(result, ['b', 'c', 'd'])
    
    def test_execute_function_slice_empty_result(self):
        """Test executing slice() function that results in empty list."""
        test_list = ['a', 'b', 'c']
        result = _execute_function('slice', [test_list, '5'])
        self.assertEqual(result, [])
    
    def test_execute_function_slice_invalid_first_param(self):
        """Test executing slice() function with non-list first parameter."""
        with self.assertRaises(ValueError) as context:
            _execute_function('slice', ['not-a-list', '0'])
        self.assertIn('must be a list', str(context.exception))
    
    def test_execute_function_slice_invalid_start(self):
        """Test executing slice() function with invalid start parameter."""
        test_list = ['a', 'b', 'c']
        with self.assertRaises(ValueError) as context:
            _execute_function('slice', [test_list, 'invalid'])
        self.assertIn('start parameter must be an integer', str(context.exception))
    
    def test_execute_function_slice_insufficient_params(self):
        """Test executing slice() function with insufficient parameters."""
        with self.assertRaises(ValueError) as context:
            _execute_function('slice', [['a', 'b']])
        self.assertIn('at least 2 parameters', str(context.exception))
    
    def test_parse_function_call_slice(self):
        """Test parsing slice() function call."""
        func_name, params = _parse_function_call('=slice($frontmatter.aliases, -1)')
        self.assertEqual(func_name, 'slice')
        self.assertEqual(len(params), 2)
        self.assertEqual(params[0], '$frontmatter.aliases')
        self.assertEqual(params[1], '-1')
    
    def test_parse_function_call_slice_with_stop(self):
        """Test parsing slice() function call with stop parameter."""
        func_name, params = _parse_function_call('=slice($frontmatter.tags, 0, 3)')
        self.assertEqual(func_name, 'slice')
        self.assertEqual(len(params), 3)
        self.assertEqual(params[0], '$frontmatter.tags')
        self.assertEqual(params[1], '0')
        self.assertEqual(params[2], '3')
    
    def test_parse_function_call_slice_with_step(self):
        """Test parsing slice() function call with step parameter."""
        func_name, params = _parse_function_call('=slice($frontmatter.items, 0, 10, 2)')
        self.assertEqual(func_name, 'slice')
        self.assertEqual(len(params), 4)
        self.assertEqual(params[0], '$frontmatter.items')
        self.assertEqual(params[1], '0')
        self.assertEqual(params[2], '10')
        self.assertEqual(params[3], '2')
    
    def test_update_frontmatter_with_compute_function_slice(self):
        """Test update with compute operation using slice() function (from spec example)."""
        # Create test file with aliases
        test_file = os.path.join(self.temp_dir, 'compute_slice_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
aliases:
  - /old-alias
  - /newest-alias
---

Content.""")
        
        # Test slice to get last element
        operations = [{'type': 'compute', 'formula': '=slice($frontmatter.aliases, -1)'}]
        results = update_frontmatter([test_file], 'aliases', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], ['/newest-alias'])
    
    def test_update_frontmatter_with_compute_function_slice_first_three(self):
        """Test update with compute operation using slice() to get first three elements."""
        # Create test file with tags
        test_file = os.path.join(self.temp_dir, 'compute_slice_test2.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
tags:
  - python
  - javascript
  - java
  - go
  - rust
---

Content.""")
        
        # Test slice to get first three elements
        operations = [{'type': 'compute', 'formula': '=slice($frontmatter.tags, 0, 3)'}]
        results = update_frontmatter([test_file], 'tags', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], ['python', 'javascript', 'java'])
    
    def test_update_frontmatter_with_compute_function_slice_every_other(self):
        """Test update with compute operation using slice() with step."""
        # Create test file with items
        test_file = os.path.join(self.temp_dir, 'compute_slice_test3.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
items:
  - item1
  - item2
  - item3
  - item4
  - item5
  - item6
---

Content.""")
        
        # Test slice to get every other element
        operations = [{'type': 'compute', 'formula': '=slice($frontmatter.items, 0, 6, 2)'}]
        results = update_frontmatter([test_file], 'items', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], ['item1', 'item3', 'item5'])

    def test_frontmatter_order_preservation(self):
        """Test that frontmatter field order is preserved after update."""
        # Create a test file with specific order of frontmatter fields
        test_file = os.path.join(self.temp_dir, 'order_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test Document
date: 2025-01-01
draft: false
author: Test Author
tags:
- tag1
- tag2
categories:
- cat1
description: A test description
---

Test content here.""")
        
        # Update the tags field
        operations = [{'type': 'compute', 'formula': 'tag3'}]
        results = update_frontmatter([test_file], 'tags', operations, False)
        
        # Verify update was successful
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        
        # Read the file using the existing parse_file function
        frontmatter_dict, _ = parse_file(test_file)
        
        # Get the field order from the parsed dictionary (Python 3.7+ maintains insertion order)
        field_order = list(frontmatter_dict.keys())
        
        # The expected order should be preserved
        expected_order = ['title', 'date', 'draft', 'author', 'tags', 'categories', 'description']
        self.assertEqual(field_order, expected_order, 
                        f"Field order not preserved. Expected {expected_order}, got {field_order}")
    
    def test_execute_function_coalesce_first_non_empty(self):
        """Test coalesce function returns first non-empty value."""
        # Test with multiple values, first one is non-empty
        result = _execute_function('coalesce', ['hello', 'world', 'test'])
        self.assertEqual(result, 'hello')
    
    def test_execute_function_coalesce_skip_empty_string(self):
        """Test coalesce function skips empty strings."""
        # Test with empty string, blank string, and valid string
        result = _execute_function('coalesce', ['', '  ', 'valid'])
        self.assertEqual(result, 'valid')
    
    def test_execute_function_coalesce_skip_none(self):
        """Test coalesce function skips None values."""
        # Test with None values
        result = _execute_function('coalesce', [None, None, 'value'])
        self.assertEqual(result, 'value')
    
    def test_execute_function_coalesce_empty_list(self):
        """Test coalesce function skips empty lists."""
        # Test with empty list and non-empty list
        result = _execute_function('coalesce', [[], ['item1']])
        self.assertEqual(result, ['item1'])
    
    def test_execute_function_coalesce_number_zero(self):
        """Test coalesce function returns number 0 (not skipped)."""
        # Test that 0 is considered a valid value
        result = _execute_function('coalesce', [None, '', 0])
        self.assertEqual(result, 0)
    
    def test_execute_function_coalesce_boolean_false(self):
        """Test coalesce function returns boolean False (not skipped)."""
        # Test that False is considered a valid value
        result = _execute_function('coalesce', [None, '', False])
        self.assertEqual(result, False)
    
    def test_execute_function_coalesce_all_empty(self):
        """Test coalesce function returns None when all values are empty."""
        # Test with all empty values
        result = _execute_function('coalesce', [None, '', '  ', []])
        self.assertIsNone(result)
    
    def test_execute_function_coalesce_single_value(self):
        """Test coalesce function with single valid value."""
        # Test with single value
        result = _execute_function('coalesce', ['only_value'])
        self.assertEqual(result, 'only_value')
    
    def test_execute_function_coalesce_non_empty_dict(self):
        """Test coalesce function with dictionaries."""
        # Test with empty dict and non-empty dict
        result = _execute_function('coalesce', [{}, {'key': 'value'}])
        self.assertEqual(result, {'key': 'value'})
    
    def test_update_frontmatter_with_compute_function_coalesce(self):
        """Test update with compute operation using coalesce() function."""
        # Create test file with some frontmatter
        test_file = os.path.join(self.temp_dir, 'compute_coalesce_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
description: ''
alt_description: 'Valid description'
---

Content.""")
        
        # Test coalesce to get first non-empty value
        operations = [{'type': 'compute', 'formula': '=coalesce($frontmatter.description, $frontmatter.alt_description, "default")'}]
        results = update_frontmatter([test_file], 'final_description', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'Valid description')
    
    def test_update_frontmatter_with_compute_function_coalesce_with_default(self):
        """Test update with compute operation using coalesce() with default value."""
        # Create test file with empty values
        test_file = os.path.join(self.temp_dir, 'compute_coalesce_default_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
description: ''
alt_description: ''
---

Content.""")
        
        # Test coalesce falls back to default
        operations = [{'type': 'compute', 'formula': '=coalesce($frontmatter.description, $frontmatter.alt_description, "default value")'}]
        results = update_frontmatter([test_file], 'final_description', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'default value')
    
    def test_update_frontmatter_with_compute_function_coalesce_placeholder_nonexistent(self):
        """Test update with compute operation using coalesce() with non-existent placeholder."""
        # Create test file
        test_file = os.path.join(self.temp_dir, 'compute_coalesce_nonexistent_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
---

Content.""")
        
        # Test coalesce with non-existent frontmatter field
        # Non-existent placeholders are returned as strings (e.g., "$frontmatter.nonexistent")
        # and should be skipped by coalesce in favor of the fallback value
        operations = [{'type': 'compute', 'formula': '=coalesce($frontmatter.nonexistent, "fallback")'}]
        results = update_frontmatter([test_file], 'result', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'fallback')
    
    def test_execute_function_coalesce_dollar_sign_literal(self):
        """Test coalesce function does not skip legitimate strings starting with '$'."""
        # Test that strings like "$100" or "$price" are not skipped
        result = _execute_function('coalesce', [None, '', '$100'])
        self.assertEqual(result, '$100')
        
        result = _execute_function('coalesce', ['$price', 'fallback'])
        self.assertEqual(result, '$price')

    # Version 0.20.0 - Tests for optional VALUE in --remove option
    
    def test_apply_remove_operation_without_value_scalar(self):
        """Test remove operation without value on scalar field (v0.20.0)."""
        # When remove_val is None, entire field should be removed
        result = apply_remove_operation("test value", None)
        self.assertIsNone(result)
    
    def test_apply_remove_operation_without_value_list(self):
        """Test remove operation without value on list field (v0.20.0)."""
        # When remove_val is None, entire list should be removed
        result = apply_remove_operation(["item1", "item2", "item3"], None)
        self.assertIsNone(result)
    
    def test_update_frontmatter_remove_entire_scalar_field(self):
        """Test removing entire scalar field with --remove (no value) (v0.20.0)."""
        operations = [{'type': 'remove', 'value': None, 'ignore_case': False, 'regex': False}]
        results = update_frontmatter([self.test_file1], 'status', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertIsNone(results[0]['new_value'])
        
        # Verify field was actually removed from file
        frontmatter_data, _ = parse_file(self.test_file1)
        self.assertNotIn('status', frontmatter_data)
    
    def test_update_frontmatter_remove_entire_list_field(self):
        """Test removing entire list field with --remove (no value) (v0.20.0)."""
        operations = [{'type': 'remove', 'value': None, 'ignore_case': False, 'regex': False}]
        results = update_frontmatter([self.test_file1], 'tags', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertIsNone(results[0]['new_value'])
        
        # Verify field was actually removed from file
        frontmatter_data, _ = parse_file(self.test_file1)
        self.assertNotIn('tags', frontmatter_data)
    
    def test_update_frontmatter_remove_nonexistent_field_silent(self):
        """Test removing non-existent field with --remove (no value) skips silently (v0.20.0)."""
        operations = [{'type': 'remove', 'value': None, 'ignore_case': False, 'regex': False}]
        results = update_frontmatter([self.test_file1], 'nonexistent', operations, False)
        
        # Should return empty results (skip silently)
        self.assertEqual(len(results), 0)
    
    def test_update_frontmatter_remove_with_value_still_works(self):
        """Test that --remove with a value still works as before (v0.20.0)."""
        operations = [{'type': 'remove', 'value': 'python', 'ignore_case': False, 'regex': False}]
        results = update_frontmatter([self.test_file1], 'tags', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        # Should have removed 'python' but kept other tags
        self.assertIn('testing', results[0]['new_value'])
        self.assertIn('automation', results[0]['new_value'])
        self.assertNotIn('python', results[0]['new_value'])


class TestVersion023Functions(unittest.TestCase):
    """Test version 0.23.0 built-in variables and functions."""
    
    def setUp(self):
        """Set up test environment."""
        # Create temporary directory
        self.temp_dir = tempfile.mkdtemp()
        
        # Create test files
        self.test_file1 = os.path.join(self.temp_dir, 'subfolder', 'test1.md')
        os.makedirs(os.path.dirname(self.test_file1), exist_ok=True)
        with open(self.test_file1, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test Document
url: /posts/original-url.html
---

This is a test document.""")
    
    def tearDown(self):
        """Clean up test environment."""
        shutil.rmtree(self.temp_dir)
    
    def test_folderpath_placeholder(self):
        """Test $folderpath placeholder."""
        expected_folderpath = os.path.dirname(self.test_file1)
        result = _resolve_placeholder('$folderpath', self.test_file1, {}, '')
        self.assertEqual(result, expected_folderpath)
    
    def test_foldername_placeholder(self):
        """Test $foldername placeholder."""
        result = _resolve_placeholder('$foldername', self.test_file1, {}, '')
        self.assertEqual(result, 'subfolder')
    
    def test_basename_function(self):
        """Test basename() function."""
        # Test with file path
        result = _execute_function('basename', ['/path/to/file.txt'])
        self.assertEqual(result, 'file')
        
        # Test with file path without extension
        result = _execute_function('basename', ['/path/to/filename'])
        self.assertEqual(result, 'filename')
        
        # Test with multiple dots
        result = _execute_function('basename', ['/path/to/file.tar.gz'])
        self.assertEqual(result, 'file.tar')
    
    def test_ltrim_function(self):
        """Test ltrim() function."""
        result = _execute_function('ltrim', ['  hello  '])
        self.assertEqual(result, 'hello  ')
        
        result = _execute_function('ltrim', ['\t\nhello'])
        self.assertEqual(result, 'hello')
    
    def test_rtrim_function(self):
        """Test rtrim() function."""
        result = _execute_function('rtrim', ['  hello  '])
        self.assertEqual(result, '  hello')
        
        result = _execute_function('rtrim', ['hello\t\n'])
        self.assertEqual(result, 'hello')
    
    def test_trim_function(self):
        """Test trim() function."""
        result = _execute_function('trim', ['  hello  '])
        self.assertEqual(result, 'hello')
        
        result = _execute_function('trim', ['\t\nhello\t\n'])
        self.assertEqual(result, 'hello')
    
    def test_truncate_function(self):
        """Test truncate() function."""
        # Test truncation
        result = _execute_function('truncate', ['hello world', 5])
        self.assertEqual(result, 'hello')
        
        # Test when string is shorter than max_length
        result = _execute_function('truncate', ['hello', 10])
        self.assertEqual(result, 'hello')
        
        # Test with exact length
        result = _execute_function('truncate', ['hello', 5])
        self.assertEqual(result, 'hello')
    
    def test_wtruncate_function(self):
        """Test wtruncate() function."""
        # Test word boundary truncation
        result = _execute_function('wtruncate', ['hello world', 10, '...'])
        self.assertEqual(result, 'hello...')
        
        # Test when string is shorter than max_length
        result = _execute_function('wtruncate', ['hello', 10, '...'])
        self.assertEqual(result, 'hello')
        
        # Test with no space in truncated part
        result = _execute_function('wtruncate', ['helloworld', 5, '...'])
        self.assertEqual(result, 'he...')
        
        # Test with longer text
        result = _execute_function('wtruncate', ['The quick brown fox jumps', 15, '...'])
        self.assertEqual(result, 'The quick...')
    
    def test_compute_with_folderpath(self):
        """Test compute operation with $folderpath."""
        operations = [{'type': 'compute', 'formula': '$folderpath'}]
        results = update_frontmatter([self.test_file1], 'folder_path', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        expected_folderpath = os.path.dirname(self.test_file1)
        self.assertEqual(results[0]['new_value'], expected_folderpath)
    
    def test_compute_with_foldername(self):
        """Test compute operation with $foldername."""
        operations = [{'type': 'compute', 'formula': '$foldername'}]
        results = update_frontmatter([self.test_file1], 'folder_name', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'subfolder')
    
    def test_compute_with_basename_function(self):
        """Test compute operation with basename() function."""
        operations = [{'type': 'compute', 'formula': '=basename($frontmatter.url)'}]
        results = update_frontmatter([self.test_file1], 'slug', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'original-url')
    
    def test_compute_with_trim_function(self):
        """Test compute operation with trim() function."""
        # First add a field with spaces
        operations = [{'type': 'compute', 'formula': '  spaced title  '}]
        results = update_frontmatter([self.test_file1], 'temp_title', operations, False)
        
        # Now trim it
        operations = [{'type': 'compute', 'formula': '=trim($frontmatter.temp_title)'}]
        results = update_frontmatter([self.test_file1], 'clean_title', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'spaced title')
    
    def test_compute_with_truncate_function(self):
        """Test compute operation with truncate() function."""
        operations = [{'type': 'compute', 'formula': '=truncate($frontmatter.title, 10)'}]
        results = update_frontmatter([self.test_file1], 'short_title', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'Test Docum')
    
    def test_compute_with_wtruncate_function(self):
        """Test compute operation with wtruncate() function."""
        operations = [{'type': 'compute', 'formula': '=wtruncate($frontmatter.title, 10, ...)'}]
        results = update_frontmatter([self.test_file1], 'short_title', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'Test...')
    
    def test_path_function(self):
        """Test path() function."""
        # Test with multiple path segments
        result = _execute_function('path', ['home', 'user', 'documents'])
        expected = os.path.join('home', 'user', 'documents')
        self.assertEqual(result, expected)
        
        # Test with single segment
        result = _execute_function('path', ['folder'])
        self.assertEqual(result, 'folder')
        
        # Test with absolute path components
        result = _execute_function('path', ['/home', 'user', 'file.txt'])
        expected = os.path.join('/home', 'user', 'file.txt')
        self.assertEqual(result, expected)
    
    def test_compute_with_path_function(self):
        """Test compute operation with path() function."""
        operations = [{'type': 'compute', 'formula': '=path($folderpath, output, data.json)'}]
        results = update_frontmatter([self.test_file1], 'output_path', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        expected_path = os.path.join(os.path.dirname(self.test_file1), 'output', 'data.json')
        self.assertEqual(results[0]['new_value'], expected_path)
    
    def test_dollar_prefix_function_call(self):
        """Test function calls with $ prefix (v0.23.0)."""
        # Test $concat function at the beginning
        result = _execute_function('concat', ['hello', ' ', 'world'])
        self.assertEqual(result, 'hello world')
        
        # Test with evaluate_formula
        from fmu.update import evaluate_formula
        result = evaluate_formula('$concat(hello, world)', self.test_file1, {}, '')
        self.assertEqual(result, 'helloworld')
    
    def test_nested_function_calls(self):
        """Test nested function calls with $ prefix (v0.23.0)."""
        from fmu.update import evaluate_formula
        
        # Test nested function: path with concat inside
        result = evaluate_formula('=path($folderpath, $concat(output, .txt))', self.test_file1, {}, '')
        expected = os.path.join(os.path.dirname(self.test_file1), 'output.txt')
        self.assertEqual(result, expected)
        
        # Test nested function: concat with trim inside
        result = evaluate_formula('$concat($trim(  hello  ), $trim(  world  ))', self.test_file1, {}, '')
        self.assertEqual(result, 'helloworld')
    
    def test_compute_with_dollar_prefix_function(self):
        """Test compute operation with $ prefix function call (v0.23.0)."""
        # Create a test file with URL
        operations = [{'type': 'compute', 'formula': '$basename($frontmatter.url)'}]
        results = update_frontmatter([self.test_file1], 'slug', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'original-url')
    
    def test_compute_with_nested_dollar_functions(self):
        """Test compute operation with nested $ prefix functions (v0.23.0)."""
        # Test path with nested concat
        operations = [{'type': 'compute', 'formula': '=path($folderpath, $concat(test, .json))'}]
        results = update_frontmatter([self.test_file1], 'output_file', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        expected = os.path.join(os.path.dirname(self.test_file1), 'test.json')
        self.assertEqual(results[0]['new_value'], expected)
    
    def test_flat_list_function(self):
        """Test flat_list() function (v0.23.0)."""
        # Test with simple elements
        result = _execute_function('flat_list', ['a', 'b', 'c'])
        self.assertEqual(result, ['a', 'b', 'c'])
        
        # Test with list elements
        result = _execute_function('flat_list', [['a', 'b'], 'c', ['d', 'e']])
        self.assertEqual(result, ['a', 'b', 'c', 'd', 'e'])
        
        # Test with mixed types
        result = _execute_function('flat_list', ['text', 1, [2, 3], 'more'])
        self.assertEqual(result, ['text', 1, 2, 3, 'more'])
        
        # Test with single list
        result = _execute_function('flat_list', [['x', 'y', 'z']])
        self.assertEqual(result, ['x', 'y', 'z'])
        
        # Test with empty list
        result = _execute_function('flat_list', [[], 'a', []])
        self.assertEqual(result, ['a'])
    
    def test_compute_with_flat_list_function(self):
        """Test compute operation with flat_list() function (v0.23.0)."""
        # Create a file with tags
        operations = [{'type': 'compute', 'formula': '=flat_list(new-tag, $frontmatter.url)'}]
        results = update_frontmatter([self.test_file1], 'combined', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], ['new-tag', '/posts/original-url.html'])
    
    def test_compute_with_flat_list_and_slice(self):
        """Test compute operation combining flat_list() with slice() (v0.23.0)."""
        # First create a tags list
        with open(self.test_file1, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test Document
url: /posts/original-url.html
tags:
  - python
  - javascript
  - ruby
---

This is a test document.""")
        
        # Use flat_list to combine new tags with existing ones
        operations = [{'type': 'compute', 'formula': '=flat_list(golang, $frontmatter.tags, rust)'}]
        results = update_frontmatter([self.test_file1], 'all_tags', operations, False)
        
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], ['golang', 'python', 'javascript', 'ruby', 'rust'])

    # =========================================================================
    # Version 0.25.0: foreach, join, $element tests
    # =========================================================================

    def test_execute_function_join_basic(self):
        """Test join() function with 2 parameters."""
        result = _execute_function('join', [['a', 'b', 'c'], ', '])
        self.assertEqual(result, 'a, b, c')

    def test_execute_function_join_single_element(self):
        """Test join() function with single element array."""
        result = _execute_function('join', [['only'], ' '])
        self.assertEqual(result, 'only')

    def test_execute_function_join_empty_array(self):
        """Test join() function with empty array."""
        result = _execute_function('join', [[], ' '])
        self.assertEqual(result, '')

    def test_execute_function_join_with_max_length_fits(self):
        """Test join() with max_length when all elements fit."""
        result = _execute_function('join', [['a', 'b', 'c'], ' ', 10])
        self.assertEqual(result, 'a b c')

    def test_execute_function_join_with_max_length_stops_early(self):
        """Test join() with max_length stops when string would exceed limit."""
        result = _execute_function('join', [['hello', 'world', 'test'], ' ', 10])
        self.assertEqual(result, 'hello')

    def test_execute_function_join_with_max_length_exact(self):
        """Test join() with max_length where last element fits exactly."""
        result = _execute_function('join', [['ab', 'cd'], ' ', 5])
        self.assertEqual(result, 'ab cd')

    def test_execute_function_join_with_max_length_second_overflow(self):
        """Test join() with max_length where second element causes overflow."""
        result = _execute_function('join', [['abc', 'def'], ' ', 6])
        # 'abc' = 3 chars, 'abc def' = 7 chars > 6 → only 'abc'
        self.assertEqual(result, 'abc')

    def test_execute_function_join_scalar_input(self):
        """Test join() with scalar (non-list) input."""
        result = _execute_function('join', ['hello', '-'])
        self.assertEqual(result, 'hello')

    def test_execute_function_join_missing_params(self):
        """Test join() raises error with insufficient parameters."""
        with self.assertRaises(ValueError):
            _execute_function('join', [['a', 'b']])

    def test_evaluate_formula_foreach_basic(self):
        """Test foreach() with basic array and expression."""
        frontmatter = {'countries': ['USA', 'France', 'Japan']}
        result = evaluate_formula(
            "=foreach($frontmatter.countries, concat('#', $element))",
            '/test/file.md', frontmatter, ''
        )
        self.assertEqual(result, ['#USA', '#France', '#Japan'])

    def test_evaluate_formula_foreach_with_dollar_prefix(self):
        """Test foreach() called with $ prefix."""
        frontmatter = {'tags': ['python', 'testing']}
        result = evaluate_formula(
            "$foreach($frontmatter.tags, concat('@', $element))",
            '/test/file.md', frontmatter, ''
        )
        self.assertEqual(result, ['@python', '@testing'])

    def test_evaluate_formula_foreach_plural_frontmatters(self):
        """Test foreach() with $frontmatters. (plural) alias."""
        frontmatter = {'countries': ['USA', 'France']}
        result = evaluate_formula(
            "=foreach($frontmatters.countries, concat('#', $element))",
            '/test/file.md', frontmatter, ''
        )
        self.assertEqual(result, ['#USA', '#France'])

    def test_evaluate_formula_foreach_empty_array(self):
        """Test foreach() with empty array returns empty list."""
        frontmatter = {'tags': []}
        result = evaluate_formula(
            "=foreach($frontmatter.tags, concat('#', $element))",
            '/test/file.md', frontmatter, ''
        )
        self.assertEqual(result, [])

    def test_evaluate_formula_foreach_missing_frontmatter(self):
        """Test foreach() with non-existent frontmatter returns empty list."""
        frontmatter = {}
        result = evaluate_formula(
            "=foreach($frontmatter.nonexistent, concat('#', $element))",
            '/test/file.md', frontmatter, ''
        )
        # Non-existent frontmatter returns the placeholder string, not a list
        # foreach over a non-list returns empty list
        self.assertEqual(result, [])

    def test_evaluate_formula_element_placeholder(self):
        """Test $element placeholder is accessible inside foreach."""
        frontmatter = {'items': ['apple', 'banana', 'cherry']}
        result = evaluate_formula(
            "=foreach($frontmatter.items, $element)",
            '/test/file.md', frontmatter, ''
        )
        self.assertEqual(result, ['apple', 'banana', 'cherry'])

    def test_evaluate_formula_join_with_foreach(self):
        """Test join() combined with foreach() to produce a string."""
        frontmatter = {'countries': ['USA', 'France', 'Japan']}
        result = evaluate_formula(
            "=join($foreach($frontmatter.countries, concat('#', $element)), ' ')",
            '/test/file.md', frontmatter, ''
        )
        self.assertEqual(result, '#USA #France #Japan')

    def test_evaluate_formula_join_with_foreach_and_max_length(self):
        """Test join() with foreach and max_length stops appropriately."""
        frontmatter = {'countries': ['country1', 'country2']}
        result = evaluate_formula(
            "=join($foreach($frontmatter.countries, concat('#', $element)), ' ', 10)",
            '/test/file.md', frontmatter, ''
        )
        # '#country1' = 9 chars ≤ 10, '#country1 #country2' = 19 chars > 10
        self.assertEqual(result, '#country1')

    def test_evaluate_formula_join_basic(self):
        """Test join() function in evaluate_formula via frontmatter array."""
        frontmatter = {'items': ['a', 'b', 'c']}
        result = evaluate_formula(
            "=join($frontmatter.items, '-')",
            '/test/file.md', frontmatter, ''
        )
        self.assertEqual(result, 'a-b-c')

    def test_resolve_placeholder_element_inside_foreach(self):
        """Test $element placeholder resolves correctly inside foreach."""
        frontmatter = {'names': ['Alice', 'Bob']}
        result = evaluate_formula(
            "=foreach($frontmatter.names, $element)",
            '/test/file.md', frontmatter, ''
        )
        self.assertEqual(result, ['Alice', 'Bob'])

    def test_resolve_placeholder_element_outside_foreach(self):
        """Test $element placeholder outside foreach returns unresolved."""
        result = _resolve_placeholder('$element', '/test/file.md', {}, '', element_context=None)
        self.assertEqual(result, '$element')

    def test_resolve_placeholder_element_with_context(self):
        """Test $element placeholder with element_context returns value."""
        result = _resolve_placeholder('$element', '/test/file.md', {}, '', element_context='hello')
        self.assertEqual(result, 'hello')

    def test_compute_foreach_updates_frontmatter(self):
        """Test that foreach compute operation updates frontmatter in file."""
        # Create test file with tags array
        test_file = os.path.join(self.temp_dir, 'foreach_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
tags:
- python
- testing
---

Content.""")

        operations = [{'type': 'compute', 'formula': '=foreach($frontmatter.tags, concat(\'#\', $element))'}]
        results = update_frontmatter([test_file], 'hashtags', operations, False)

        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], ['#python', '#testing'])

    def test_compute_join_with_foreach_updates_frontmatter(self):
        """Test join with foreach compute operation updates frontmatter."""
        test_file = os.path.join(self.temp_dir, 'join_foreach_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
tags:
- python
- testing
---

Content.""")

        operations = [{'type': 'compute', 'formula': "=join($foreach($frontmatter.tags, concat('#', $element)), ' ')"}]
        results = update_frontmatter([test_file], 'hashtag_string', operations, False)

        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], '#python #testing')

    def test_compute_join_max_length_updates_frontmatter(self):
        """Test join with max_length compute operation updates frontmatter."""
        test_file = os.path.join(self.temp_dir, 'join_max_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
title: Test
tags:
- python
- javascript
- go
---

Content.""")

        # '#python' = 7 chars, '#python #javascript' = 19 chars > 10
        operations = [{'type': 'compute', 'formula': "=join($foreach($frontmatter.tags, concat('#', $element)), ' ', 10)"}]
        results = update_frontmatter([test_file], 'short_tags', operations, False)

        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], '#python')

    # =========================================================================
    # Version 0.26.0: Case functions + concat newline handling
    # =========================================================================

    def test_execute_function_upper(self):
        """Test upper() case function."""
        result = _execute_function('upper', ['hello world'])
        self.assertEqual(result, 'HELLO WORLD')

    def test_execute_function_lower(self):
        """Test lower() case function."""
        result = _execute_function('lower', ['Hello World'])
        self.assertEqual(result, 'hello world')

    def test_execute_function_sentence_case(self):
        """Test sentenceCase() case function."""
        result = _execute_function('sentenceCase', ['hello world'])
        self.assertEqual(result, 'Hello world')

    def test_execute_function_title_case(self):
        """Test titleCase() case function."""
        result = _execute_function('titleCase', ["can't stop"]) 
        self.assertEqual(result, "Can't Stop")

    def test_execute_function_snake_case(self):
        """Test snakeCase() case function."""
        result = _execute_function('snakeCase', ['Hello World'])
        self.assertEqual(result, 'hello_world')

    def test_execute_function_kebab_case(self):
        """Test kebabCase() case function."""
        result = _execute_function('kebabCase', ['Hello World'])
        self.assertEqual(result, 'hello-world')

    def test_execute_function_hashtag_case(self):
        """Test hashtagCase() case function."""
        result = _execute_function('hashtagCase', ['hello world'])
        self.assertEqual(result, '#HelloWorld')

    def test_evaluate_formula_case_functions(self):
        """Test case functions in evaluate_formula()."""
        self.assertEqual(evaluate_formula('=upper(hello)', '/test/file.md', {}, ''), 'HELLO')
        self.assertEqual(evaluate_formula('=lower(HELLO)', '/test/file.md', {}, ''), 'hello')
        self.assertEqual(evaluate_formula('=sentenceCase(hello world)', '/test/file.md', {}, ''), 'Hello world')
        self.assertEqual(evaluate_formula('=titleCase(hello world)', '/test/file.md', {}, ''), 'Hello World')
        self.assertEqual(evaluate_formula('=snakeCase(Hello World)', '/test/file.md', {}, ''), 'hello_world')
        self.assertEqual(evaluate_formula('=kebabCase(Hello World)', '/test/file.md', {}, ''), 'hello-world')

    def test_compute_case_function_updates_frontmatter(self):
        """Test compute operation with case function updates frontmatter."""
        test_file = os.path.join(self.temp_dir, 'case_compute_test.md')
        with open(test_file, 'w', encoding='utf-8') as f:
            f.write("""---
author: jane smith
---

Content.""")

        operations = [{'type': 'compute', 'formula': '=titleCase($frontmatter.author)'}]
        results = update_frontmatter([test_file], 'author', operations, False)

        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['changes_made'])
        self.assertEqual(results[0]['new_value'], 'Jane Smith')

    def test_evaluate_formula_concat_with_newline_escape(self):
        """Test concat() with '\\n' produces an actual newline."""
        result = evaluate_formula("=concat('a', '\\n', 'b')", '/test/file.md', {}, '')
        self.assertEqual(result, 'a\nb')


if __name__ == '__main__':
    unittest.main()
