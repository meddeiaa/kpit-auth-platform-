"""
Robot File Manager.

Ce module gère l'écriture, la modification et la suppression
directement dans les fichiers .robot physiques.
"""
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

from app.services.robot_parser import get_default_parser
from app.utils.safe_paths import UnsafePathError, resolve_suite

class RobotFileManager:
    
    def __init__(self, suites_directory: str):
        self.suites_dir = Path(suites_directory)
    
    def _create_backup(self, file_path: str):
        """Crée une copie de sécurité avant modification."""
        if os.path.exists(file_path):
            backup_path = f"{file_path}.bak"
            shutil.copy2(file_path, backup_path)
            
    def _generate_new_id(self, suite_name: str) -> str:
        """Génère un nouvel ID (ex: TC-901) basé sur l'existant."""
        parser = get_default_parser()
        file_path = resolve_suite(self.suites_dir, suite_name)
        tests = parser.parse_file(file_path)
        
        max_num = 900  # Les tests custom commencent à 900
        for t in tests:
            if t['id'].startswith('TC-'):
                try:
                    num = int(t['id'].replace('TC-', ''))
                    if num > max_num:
                        max_num = num
                except ValueError:
                    pass
                    
        return f"TC-{max_num + 1}"

    def add_test_case(self, suite_name: str, data: Dict) -> Tuple[bool, str, Dict]:
        """Ajoute un nouveau test à la fin du fichier .robot."""
        try:
            file_path = resolve_suite(self.suites_dir, suite_name)
        except UnsafePathError:
            return False, "Invalid suite file", {}
        
        if not file_path.exists():
            return False, f"File {suite_name} not found", {}
            
        self._create_backup(str(file_path))
        
        try:
            test_id = self._generate_new_id(suite_name)
        except UnsafePathError:
            return False, "Invalid suite file", {}
        test_name = data.get('name', 'Untitled Test')
        doc = data.get('documentation', 'Auto-generated test case.')
        tags = data.get('tags', ['custom'])
        
        # Formater les tags avec des espaces (ex: tag1    tag2)
        tags_str = '    '.join(tags)
        
        # Générer le bloc de code Robot Framework
        new_test_block = f"\n\n{test_id} {test_name}\n"
        new_test_block += f"    [Documentation]    {doc}\n"
        
        if tags:
            new_test_block += f"    [Tags]             {tags_str}\n"
            
        new_test_block += "    \n"
        new_test_block += "    # Auto-generated steps\n"
        new_test_block += "    Log    ✅ This is an auto-generated test case\n"
        new_test_block += "    Sleep    1s    reason=Simulate test execution\n"
        
        # Ajouter à la fin du fichier
        with open(file_path, 'a', encoding='utf-8') as f:
            f.write(new_test_block)
            
        return True, "Test created successfully", {
            "id": test_id,
            "name": f"{test_id} {test_name}",
            "file_name": suite_name
        }

    def delete_test_case(self, suite_name: str, test_id: str) -> Tuple[bool, str]:
        """Supprime un test complet d'un fichier .robot via Regex (par ID ou nom)."""
        try:
            file_path = resolve_suite(self.suites_dir, suite_name)
        except UnsafePathError:
            return False, "Invalid suite file"
        
        if not file_path.exists():
            return False, f"File {suite_name} not found"
            
        self._create_backup(str(file_path))
        
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
            
        # IMPORTANT : re.escape pour gérer les espaces et caractères spéciaux dans les noms de tests IA.
        # La frontière (?=[ \t]|$) évite que "TC-10" ne corresponde aussi à "TC-101".
        escaped_id = re.escape(test_id.strip())
        pattern = re.compile(rf"^{escaped_id}(?=[ \t]|$).*?(?=\n\S|\Z)", re.MULTILINE | re.DOTALL)
        
        if not pattern.search(content):
            return False, f"Test {test_id} not found in {suite_name}"
            
        new_content = pattern.sub("", content)
        new_content = re.sub(r'\n{3,}', '\n\n', new_content)
        
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(new_content)
            
        return True, "Test deleted successfully"

    def update_test_case(self, suite_name: str, test_id: str, data: Dict) -> Tuple[bool, str]:
        """Modifie un test en le supprimant puis en le recréant à sa place."""
        try:
            file_path = resolve_suite(self.suites_dir, suite_name)
        except UnsafePathError:
            return False, "Invalid suite file"
        
        if not file_path.exists():
            return False, f"File {suite_name} not found"
            
        self._create_backup(str(file_path))
        
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
            
        escaped_id = re.escape(test_id.strip())
        pattern = re.compile(rf"^{escaped_id}(?=[ \t]|$).*?(?=\n\S|\Z)", re.MULTILINE | re.DOTALL)
        match = pattern.search(content)
        
        if not match:
            return False, f"Test {test_id} not found"
            
        old_block = match.group(0)
        
        steps_match = re.search(r'(?:\[Tags\].*?\n|\[Documentation\].*?\n)+(.*)', old_block, re.DOTALL)
        steps_content = steps_match.group(1) if steps_match else "\n    Log    No steps found"
        
        old_name = old_block.split('\n')[0].replace(test_id, '').strip()
        new_name = data.get('name', old_name or test_id)
        new_doc = data.get('documentation', 'Updated test case.')
        new_tags = data.get('tags', ['custom'])
        tags_str = '    '.join(new_tags)
        
        new_test_block = f"{test_id} {new_name}\n" if test_id != new_name else f"{new_name}\n"
        new_test_block += f"    [Documentation]    {new_doc}\n"
        if new_tags:
            new_test_block += f"    [Tags]             {tags_str}\n"
        new_test_block += steps_content
        
        new_content = content.replace(old_block, new_test_block)
        
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(new_content)
            
        return True, "Test updated successfully"


def get_file_manager() -> RobotFileManager:
    current_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.abspath(os.path.join(current_dir, '..', '..', '..'))
    suites_path = os.path.join(project_root, 'robot_tests', 'suites')
    return RobotFileManager(suites_path)
