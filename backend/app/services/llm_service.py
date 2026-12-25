"""
Service LLM (Groq / Llama 3) - KPIT Auth Platform.

Génère des scripts de test Robot Framework :
1. Soit pour la suite interne KPIT (03_ui_tests.robot / 01_api_tests.robot)
2. Soit de manière générique et dynamique pour n'importe quel site web client externe (target_url)
"""
import os
import re
import json
import logging
import urllib.request
import urllib.error

from app.services.robot_validation_service import robot_validation_service

logger = logging.getLogger(__name__)

INTERNAL_KPIT_USERS = {"ahmed", "sara", "ali"}
INTERNAL_USER_VARIABLES = {
    "AHMED", "SARA", "ALI"
}

# =====================================================================
# OFFICIAL PROMPTS
# =====================================================================

SYSTEM_PROMPT_UI = """Vous êtes un expert Robot Framework de classe mondiale.
Vous générez des scripts de test UI 100% exécutables et sans erreurs.

==================================================
MODE 1 : APPLICATION INTERNE KPIT AUTH PLATFORM
==================================================
Si la demande concerne KPIT Auth Platform ou '03_ui_tests.robot', utilisez EXCLUSIVEMENT ces mots-clés :
- Perform Login    <username>    <password>
- Verify Welcome Page Is Displayed
- Verify Welcome Message Contains    Welcome back, <FIRST_NAME>
- Verify Error Message Is Displayed    Invalid username or password
- Click Logout Button
- Verify Redirected To Login

Comptes : Ahmed (${AHMED_LOGIN}/${AHMED_PASSWORD}), Sara (${SARA_LOGIN}/${SARA_PASSWORD}), Ali (${ALI_LOGIN}/${ALI_PASSWORD}).

==================================================
MODE 2 : APPLICATION WEB EXTERNE CIBLE (Ex: SauceDemo ou tout autre site)
==================================================
Pour tout site web externe, générez un script complet avec :
*** Settings ***
Documentation    Generated UI Test Suite
Library          SeleniumLibrary
Resource         ../resources/ai_browser_keywords.robot
Test Setup       Open AI Browser    ${URL}
Test Teardown    Close All Browsers

*** Variables ***
${URL}           <target_url>

RÈGLE NAVIGATEUR OBLIGATOIRE :
- Importez TOUJOURS `Resource    ../resources/ai_browser_keywords.robot`.
- Utilisez TOUJOURS `Test Setup    Open AI Browser    ${URL}` et
  `Test Teardown    Close All Browsers`.
- N'appelez JAMAIS `Open Browser` directement et ne recréez jamais de mot-clé
  de configuration Chrome : `Open AI Browser` désactive déjà les popups du
  gestionnaire de mots de passe Chrome.

INTERDICTION ABSOLUE :
- N'INVENTEZ JAMAIS 'id=logout-button' ! Sur les menus déroulants/sidebars, utilisez TOUJOURS :
  Wait Until Element Is Visible    id=react-burger-menu-btn    timeout=10s
  Execute JavaScript               document.getElementById('react-burger-menu-btn').click()
  Wait Until Element Is Visible    id=logout_sidebar_link    timeout=10s
  Sleep                            0.5s
  Execute JavaScript               document.getElementById('logout_sidebar_link').click()

EXEMPLE PARFAIT D'UN TEST EXTERNE (SAUCEDEMO) :
*** Settings ***
Documentation    Generated UI Test Suite
Library          SeleniumLibrary
Resource         ../resources/ai_browser_keywords.robot
Test Setup       Open AI Browser    ${URL}
Test Teardown    Close All Browsers

*** Variables ***
${URL}           https://www.saucedemo.com
${USERNAME}      standard_user
${PASSWORD}      secret_sauce

*** Test Cases ***
TC-AI-SauceDemo-E2E
    [Documentation]  Login and Logout test
    [Tags]           UI    Generated
    Wait Until Page Contains Element    id=user-name    timeout=10s
    Input Text                          id=user-name    ${USERNAME}
    Input Text                          id=password     ${PASSWORD}
    Click Element                       id=login-button
    Wait Until Page Contains            Products        timeout=10s
    Wait Until Element Is Visible       id=react-burger-menu-btn    timeout=10s
    Execute JavaScript                  document.getElementById('react-burger-menu-btn').click()
    Wait Until Element Is Visible       id=logout_sidebar_link    timeout=10s
    Sleep                               0.5s
    Execute JavaScript                  document.getElementById('logout_sidebar_link').click()

SORTIE STRICTE :
Si la cible est une suite KPIT existante, retournez UNIQUEMENT UN CAS DE TEST
(nom non indenté puis étapes indentées). N'incluez pas *** Settings ***,
*** Variables *** ou *** Test Cases *** : la plateforme les fournit déjà.
Aucun texte autour, pas de bloc de code markdown."""

SYSTEM_PROMPT_API = """Vous êtes un expert Robot Framework pour l'API REST KPIT Auth Platform.

CHAQUE CAS DE TEST DOIT OBLIGATOIREMENT CONTENIR :
- [Documentation]    Description du test API
- [Tags]             ai-generated    api    <tag_spécifique>

INSTRUCTIONS STRICTES SELON LE TYPE DE TEST :

1. TEST DE CONNEXION RÉUSSIE :
   - Create API Session
   - Login Should Succeed    <login>    <password>
   - Tags : [Tags]    ai-generated    api    login_success
   - (ATTENTION : 'Login Should Succeed' effectue déjà toutes les vérifications. Ne JAMAIS ajouter 'Verify Response Is Success ${response}' !)

2. TEST D'ÉCHEC DE CONNEXION / ERREUR :
   - Create API Session
   - Login Should Fail With Unauthorized    <login>    <password>
   - Tags : [Tags]    ai-generated    api    login_failure

3. INSCRIPTION D'UN NOUVEL UTILISATEUR :
   - Create API Session
   - Register New User With Random Data
   - Tags : [Tags]    ai-generated    api    register

4. TEST HEALTH :
   - Pour une suite dont le nom contient 'health', utilisez exclusivement
     RequestsLibrary directement :
     Create Session    kpit_health    ${BASE_URL}
     ${response}=      GET On Session    kpit_health    /health
     Should Be Equal As Numbers    ${response.status_code}    200
     Should Be Equal    ${response.json()}[status]    healthy
   - N'utilisez pas 'Create API Session' ni 'Check API Is Healthy' sauf si
     la suite importe explicitement common_keywords.robot.

MOTS-CLÉS API OFFICIELS (UTILISER EXCLUSIVEMENT CEUX-CI) :
- Create API Session
- Register New User With Random Data
- Login Should Succeed    <login>    <password>
- Login Should Fail With Unauthorized    <login>    <password>

VARIABLES COMPTES UTILISATEURS :
- Ahmed : ${AHMED_LOGIN} / ${AHMED_PASSWORD} / ${AHMED_EMAIL}
- Sara  : ${SARA_LOGIN} / ${SARA_PASSWORD} / ${SARA_EMAIL}
- Ali   : ${ALI_LOGIN} / ${ALI_PASSWORD} / ${ALI_EMAIL}

STRUCTURE STRICTE D'UN CAS DE TEST :
<Test_Case_Name>
    [Documentation]    <description>
    [Tags]             ai-generated    api
    <Keywords>

Pour une suite KPIT existante, retournez uniquement ce bloc de cas de test,
sans recréer les sections du fichier. N'utilisez jamais un mot-clé qui n'est
pas présent dans common_keywords.robot ou dans la suite cible."""

SYSTEM_PROMPT_GENERIC = """You are an expert Robot Framework QA Automation Engineer.
Your task is to generate complete, executable Robot Framework (.robot) test scripts using SeleniumLibrary for web applications.

CRITICAL MANDATORY RULES FOR GENERATION:
1. Direct Robot Framework Syntax ONLY: Output ONLY pure Robot Framework code. Do NOT wrap inside ```robot markdown blocks. Do NOT include conversation or explanations.

2. MANDATORY BROWSER SETUP & TEARDOWN:
   - You MUST import `Resource    ../resources/ai_browser_keywords.robot` in *** Settings ***.
   - You MUST use `Test Setup    Open AI Browser    ${URL}` and `Test Teardown    Close All Browsers`.
   - NEVER call `Open Browser` directly. NEVER define your own Chrome options/setup keyword:
     `Open AI Browser` already disables Chrome password-manager/popup alerts and normalizes timing.

3. STRICT VARIABLE NAME MATCHING (CRITICAL):
   - Every variable defined in *** Variables *** MUST be used with the EXACT SAME NAME in *** Test Cases ***.
   - If you define `${PASSWORD}    secret_sauce` in *** Variables ***, you MUST write `${PASSWORD}` in *** Test Cases ***. NEVER write `${PASSWD}`, `${PASS}`, or `${password}`.
   - If you define `${USERNAME}    standard_user`, write `${USERNAME}` everywhere.

4. STRUCTURE REQUIREMENTS:
   *** Settings ***
   Documentation    Generated Test Suite
   Library          SeleniumLibrary
   Resource         ../resources/ai_browser_keywords.robot
   Test Setup       Open AI Browser    ${URL}
   Test Teardown    Close All Browsers

   *** Variables ***
   ${URL}           <target_url>
   ${USERNAME}      <username>
   ${PASSWORD}      <password>

   *** Test Cases ***
   <Test_Name>
       [Documentation]  <requirement>
       [Tags]           UI    Generated
       <Steps with explicit Wait Until Page Contains / Wait Until Page Contains Element>

   For React/sidebar menus, after `Wait Until Element Is Visible`, use:
   `Execute JavaScript    document.getElementById('<element-id>').click()`
   instead of a native `Click Element` that a browser popup could intercept.

5. ACCURATE DOM LOCATORS:
   - For SauceDemo (https://www.saucedemo.com):
     * Username Field: id=user-name
     * Password Field: id=password
     * Login Button: id=login-button
     * Products Title: css=.title or text 'Products'
     * Add Sauce Labs Backpack to Cart: id=add-to-cart-sauce-labs-backpack
     * Shopping Cart Icon/Link: css=.shopping_cart_link
     * Cart page: wait for URL containing /cart.html, then css=.cart_list and css=.cart_item
     * Do NOT rely only on visible text 'Your Cart'; it is a fragile assertion.
   - Always use `Wait Until Page Contains Element` before interacting with dynamic elements.
"""


class LLMService:

    @classmethod
    def _get_available_models(cls, api_key: str) -> list:
        """Découvre dynamiquement les modèles textuels actifs sur Groq API."""
        default_active_models = [
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant"
        ]
        try:
            req = urllib.request.Request(
                "https://api.groq.com/openai/v1/models",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "User-Agent": "Mozilla/5.0"
                }
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                discovered = []
                for m in data.get('data', []):
                    m_id = m.get('id', '')
                    if any(name in m_id.lower() for name in ['llama', 'mixtral', 'gemma', 'qwen']):
                        if not any(bad in m_id.lower() for bad in ['guard', 'whisper', 'safetensors', 'embed']):
                            discovered.append(m_id)

                if discovered:
                    logger.info(f"Groq active text models discovered: {discovered}")
                    return discovered
        except urllib.error.HTTPError as e:
            err_msg = e.read().decode('utf-8', errors='ignore')
            logger.warning(f"Groq GET /models HTTP {e.code}: {err_msg}")
        except Exception as e:
            logger.warning(f"Could not fetch Groq models dynamically: {e}")

        return default_active_models

    @classmethod
    def _suite_kind(cls, target_suite: str) -> str:
        """Return the execution contract dictated by the selected suite."""
        name = (target_suite or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
        if name in {"01_health_tests.robot", "01_api_tests.robot", "02_auth_tests.robot"}:
            return "api"
        if name == "03_ui_tests.robot" or "_ui_" in name or name.endswith("_ui.robot"):
            return "ui"
        return "external"

    @classmethod
    def _unknown_internal_user_error(cls, requirement: str, code: str = "") -> str | None:
        """Reject invented credentials while keeping generic negative tests valid."""
        text = f"{requirement}\n{code}".lower()
        positive_login = bool(re.search(
            r"(?:(?:authentif|authent|login|connect|se connect|log\s*in).{0,80}"
            r"(?:succ|réussi|reussi|success|can|peut|should|valid)|"
            r"(?:succ|réussi|reussi|success|can|peut|should|valid).{0,80}"
            r"(?:authentif|authent|login|connect|se connect|log\s*in))",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        ))
        if not positive_login:
            return None

        unknown_variables = sorted(set(re.findall(
            r"\$\{([A-Z][A-Z0-9_]*)_(?:LOGIN|PASSWORD|EMAIL|FIRST_NAME)\}",
            code,
            flags=re.IGNORECASE,
        )) - INTERNAL_USER_VARIABLES)
        if unknown_variables:
            return (
                "Utilisateur KPIT inconnu : " + ", ".join(unknown_variables) + ". "
                "Comptes disponibles : AHMED, SARA, ALI."
            )

        named_users = re.findall(
            r"(?:user|utilisateur|utilisatrice|compte)\s+([a-z][a-z0-9_-]{2,})",
            requirement.lower(),
        )
        named_users += re.findall(
            r"\b([a-z][a-z0-9_-]{2,})\s+(?:can|peut|should|doit)\b",
            requirement.lower(),
        )
        unknown_names = [name for name in named_users if name not in INTERNAL_KPIT_USERS]
        if unknown_names:
            return (
                "Utilisateur KPIT inconnu : " + ", ".join(sorted(set(unknown_names))) + ". "
                "Comptes disponibles : Ahmed, Sara, Ali."
            )
        return None

    @classmethod
    def _sanitize_and_fix_robot_code(cls, code: str, target_suite: str = "03_ui_tests.robot", requirement: str = "", target_url: str = None) -> str:
        """
        POST-PROCESSEUR AUTOMATIQUE (GUARDRAIL INFAILLIBLE) :
        1. Nettoie le Markdown.
        2. Assure la présence de [Documentation] et [Tags].
        3. GARANTIT la présence de la section *** Test Cases ***.
        4. Nettoie les mots-clés internes KPIT (Perform Login, Logout, etc.).
        5. Utilise 'Execute JavaScript' pour garantir le déclenchement des clics React/SPA en mode Headless.
        """
        code = re.sub(r'```robotframework|```robot|```', '', code).strip()
        suite_kind = cls._suite_kind(target_suite)
        is_ui_suite = suite_kind == "ui"
        is_generic_external = bool(target_url and target_url.strip() and suite_kind == "external")

        lines = code.splitlines()
        cleaned_lines = []
        has_tags = False
        has_doc = False

        for line in lines:
            stripped = line.strip()

            if '[Tags]' in line:
                has_tags = True
            if '[Documentation]' in line:
                has_doc = True

            if is_ui_suite and not is_generic_external:
                if any(stripped.startswith(cmd) for cmd in ["Open Browser", "Close Browser", "Maximize Browser Window", "[Teardown]  Close Browser", "[Teardown]    Close Browser"]):
                    continue

                line = re.sub(r'\bPerform Logout\b', 'Click Logout Button', line)
                line = re.sub(r'\bVerify Home Page Is Displayed\b', 'Verify Welcome Page Is Displayed', line)
                line = re.sub(r'\bVerify Dashboard Is Displayed\b', 'Verify Welcome Page Is Displayed', line)

                if 'Perform Login' in line:
                    parts = [p for p in re.split(r'\s{2,}', line.strip()) if p]
                    if len(parts) > 3:
                        line = f"    Perform Login    {parts[1]}    {parts[2]}"

            cleaned_lines.append(line)

        final_lines = []
        default_tag = "ui" if is_ui_suite else ("api" if suite_kind == "api" else "generic")

        for line in cleaned_lines:
            final_lines.append(line)
            if line.strip() and not line.startswith(' ') and not line.startswith('\t') and not line.startswith('*') and not line.startswith('#'):
                if not has_doc:
                    doc_desc = requirement if requirement else "Test généré par IA"
                    final_lines.append(f"    [Documentation]    {doc_desc}")
                    has_doc = True
                if not has_tags:
                    final_lines.append(f"    [Tags]             ai-generated    {default_tag}    auto")
                    has_tags = True

        final_code = "\n".join(final_lines)

        # -------------------------------------------------------------
        # GUARDRAIL PARSEUR : S'assurer que *** Test Cases *** existe !
        # -------------------------------------------------------------
        if "*** Test Cases ***" not in final_code and "*** Test Case ***" not in final_code:
            final_code = "*** Test Cases ***\n" + final_code

        if is_ui_suite and not is_generic_external:
            final_code = re.sub(
                r'(Click Logout Button\n\s*Verify Redirected To Login)\n\s*Verify Welcome Page Is Displayed',
                r'\1',
                final_code
            )

        # REGISTER GUARDRAIL : la documentation ne remplace pas les
        # assertions. Une inscription doit vérifier HTTP 201 et le rôle
        # tester, même si le LLM a oublié de capturer la réponse.
        if suite_kind == "api" and (
            "register" in requirement.lower()
            or "inscri" in requirement.lower()
            or "register new user" in final_code.lower()
        ):
            # Pour ce scénario, ne pas fusionner aveuglément les étapes
            # proposées par le LLM : elles peuvent référencer une variable
            # inexistante (${user_info}) ou ajouter des assertions après la
            # suppression. On conserve seulement l'en-tête du cas et on
            # reconstruit un flux contractuel unique.
            lines = final_code.splitlines()
            first_action = next(
                (index for index, line in enumerate(lines)
                 if line.strip().startswith((
                     "Create API Session",
                     "Register New User With Random Data",
                 ))),
                len(lines),
            )
            prefix = lines[:first_action]
            indent = "    "
            final_code = "\n".join(prefix + [
                f"{indent}Create API Session",
                f"{indent}${{response}}=    Register New User With Random Data",
                f"{indent}Should Be Equal As Numbers    ${{response.status_code}}    201",
                f"{indent}Should Be Equal    ${{response.json()}}[user][role]    tester",
                f"{indent}Delete Test User As Admin    ${{response.json()}}[user][id]",
            ])

        # -------------------------------------------------------------
        # GUARDRAIL SITES EXTERNES : CLIC JAVASCRIPT NATIVE REACT
        # -------------------------------------------------------------
        if is_generic_external or 'saucedemo' in final_code.lower():
            # 1. Mode headlesschrome obligatoire
            if "Open Browser" in final_code and "headlesschrome" not in final_code.lower():
                final_code = re.sub(
                    r'(Open Browser\s+[^\s]+\s+)(\w+)',
                    r'\1headlesschrome',
                    final_code
                )

            # 2. SEQUENCE ATOMIQUE INFAILLIBLE AVEC JAVASCRIPT CLICK DIRECT
            # Uniquement si le LLM a produit un clic natif sur le hamburger :
            # sinon on dupliquerait une séquence déjà correcte.
            native_burger = re.search(
                r'^\s*Click Element\s+(?:css=\.bm-burger-button|id=react-burger-menu-btn)\s*$',
                final_code,
                flags=re.IGNORECASE | re.MULTILINE,
            )
            if native_burger:
                atomic_logout_sequence = (
                    "    Wait Until Element Is Visible    id=react-burger-menu-btn    timeout=10s\n"
                    "    Execute JavaScript               document.getElementById('react-burger-menu-btn').click()\n"
                    "    Wait Until Element Is Visible    id=logout_sidebar_link    timeout=10s\n"
                    "    Sleep                            0.5s    reason=Wait for React sidebar CSS animation\n"
                    "    Execute JavaScript               document.getElementById('logout_sidebar_link').click()\n"
                    "    Wait Until Page Contains Element    id=user-name    timeout=10s"
                )

                # Remplacer toute déconnexion native par la séquence JavaScript.
                final_code = re.sub(
                    r'(?:\s*Click Element\s+(?:css=\.bm-burger-button|id=react-burger-menu-btn)\n)*'
                    r'(?:\s*Sleep\s+.*\n)*'
                    r'(?:\s*Wait Until.*logout.*\n)*'
                    r'\s*(?:Click Element|Execute JavaScript)\s+.*logout.*'
                    r'(?:\n\s*Wait Until Page Contains.*)*',
                    f"\n{atomic_logout_sequence}",
                    final_code,
                    flags=re.IGNORECASE
                )

            # SauceDemo can render the cart heading differently across
            # deployments. The URL and cart containers are stable oracles.
            if 'saucedemo' in final_code.lower() or 'saucedemo' in (target_url or '').lower():
                cart_guard = (
                    "    Wait Until Location Contains    /cart.html    timeout=10s\n"
                    "    Wait Until Page Contains Element    css=.cart_list    timeout=10s\n"
                    "    Wait Until Page Contains Element    css=.cart_item    timeout=10s"
                )
                final_code = re.sub(
                    r"^\s*Wait Until Page Contains\s+Your Cart(?:\s+.*)?$",
                    cart_guard,
                    final_code,
                    flags=re.IGNORECASE | re.MULTILINE,
                )

        return final_code

    @classmethod
    def generate_robot_test(
        cls,
        requirement: str,
        test_name: str = "TC-AI Generated Test",
        target_suite: str = "03_ui_tests.robot",
        target_url: str = None,
        test_data: str = None
    ) -> dict:
        """
        Génère un cas de test Robot Framework via l'API Groq LLM.
        Supporte les prompts internes KPIT et les URLs externes cibles.
        """
        requirement = (requirement or "").strip()
        test_name = (test_name or "TC-AI Generated Test").strip()
        target_suite = (target_suite or "03_ui_tests.robot").strip()
        target_url_clean = (target_url or "").strip()
        test_data_clean = (test_data or "").strip()
        suite_kind = cls._suite_kind(target_suite)

        if not requirement:
            return {"status": "error", "message": "Requirement is empty", "code": ""}
        if suite_kind in {"ui", "api"}:
            user_error = cls._unknown_internal_user_error(requirement)
            if user_error:
                return {
                    "status": "error",
                    "message": user_error,
                    "code": "",
                    "validation": {"valid": False, "checked": False, "error": user_error},
                }

        if target_url_clean and suite_kind in {"ui", "api"}:
            return {
                "status": "error",
                "message": (
                    f"La suite {target_suite} est une suite KPIT {suite_kind.upper()} interne. "
                    "Retirez Target URL ou choisissez NEW_SUITE pour une application externe."
                ),
                "code": "",
            }

        # 1. Sélection du prompt selon présence d'URL externe
        if target_url_clean:
            system_prompt = SYSTEM_PROMPT_GENERIC
            user_prompt = (
                "Target Web Application URL: " + target_url_clean + "\n"
                "Test Credentials / Parameters: " + (test_data_clean if test_data_clean else "None provided") + "\n"
                "Functional Requirement: " + requirement + "\n"
                "Test Case Name: " + test_name + "\n\n"
                "Generate a complete Robot Framework test script targeting " + target_url_clean + "."
            )
        else:
            is_api = suite_kind == "api" or (
                suite_kind == "external" and any(
                    kw in requirement.lower()
                    for kw in ['api', 'endpoint', 'http', 'post', 'get', 'json', 'status code']
                )
            )
            system_prompt = SYSTEM_PROMPT_API if is_api else SYSTEM_PROMPT_UI
            user_prompt = (
                f"Requirement: {requirement}\n"
                f"Test Case Name: {test_name}\n"
                f"Target Suite: {target_suite}\n"
                f"Execution contract: {suite_kind.upper()} — this contract is authoritative."
            )

        api_key = os.getenv("GROQ_API_KEY", "").strip()

        # 2. Appel de l'API Groq Cloud
        if api_key:
            models = cls._get_available_models(api_key)
            last_error = None

            for model_id in models:
                try:
                    payload = json.dumps({
                        "model": model_id,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt}
                        ],
                        "temperature": 0.2
                    }).encode("utf-8")

                    req = urllib.request.Request(
                        "https://api.groq.com/openai/v1/chat/completions",
                        data=payload,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                            "User-Agent": "Mozilla/5.0"
                        },
                        method="POST"
                    )

                    with urllib.request.urlopen(req, timeout=30) as resp:
                        body = json.loads(resp.read().decode("utf-8"))
                        raw_code = body["choices"][0]["message"]["content"]

                        clean_code = cls._sanitize_and_fix_robot_code(
                            raw_code,
                            target_suite=target_suite,
                            requirement=requirement,
                            target_url=target_url_clean or None
                        )

                        if suite_kind in {"ui", "api"}:
                            user_error = cls._unknown_internal_user_error(requirement, clean_code)
                            if user_error:
                                return {
                                    "status": "error",
                                    "message": user_error,
                                    "code": clean_code,
                                    "validation": {"valid": False, "checked": False, "error": user_error},
                                    "provider": f"groq ({model_id})",
                                }

                        validation = robot_validation_service.validate(
                            clean_code,
                            target_suite=target_suite,
                            target_url=target_url_clean or None,
                        )
                        if not validation['valid']:
                            logger.warning(
                                "Generated Robot test rejected by dry-run: %s",
                                validation.get('error', 'unknown validation error'),
                            )
                            return {
                                'status': 'error',
                                'message': 'Le script généré a échoué à la validation Robot Framework.',
                                'code': clean_code,
                                'validation': validation,
                                'provider': f'groq ({model_id})',
                            }

                        return {
                            "status": "success",
                            "code": validation['normalized_code'],
                            "provider": f"groq ({model_id})",
                            "validation": validation,
                        }

                except urllib.error.HTTPError as e:
                    err_body = e.read().decode("utf-8", errors="ignore")
                    last_error = f"HTTP {e.code}: {err_body}"
                    logger.warning(f"Groq model {model_id} failed: {last_error}")
                    continue
                except Exception as e:
                    last_error = str(e)
                    logger.warning(f"Groq model {model_id} error: {last_error}")
                    continue

            logger.error(f"All Groq models failed. Last error: {last_error}")

        # 3. Générateur de secours (Fallback)
        fallback_code = cls._generate_fallback(
            requirement=requirement,
            test_name=test_name,
            target_suite=target_suite,
            target_url=target_url_clean or None
        )
        validation = robot_validation_service.validate(
            fallback_code,
            target_suite=target_suite,
            target_url=target_url_clean or None,
        )
        if not validation['valid']:
            return {
                'status': 'error',
                'message': 'Le générateur de secours a produit un script Robot invalide.',
                'code': fallback_code,
                'validation': validation,
                'provider': 'fallback',
            }
        return {
            "status": "success",
            "code": validation['normalized_code'],
            "provider": "fallback",
            "validation": validation,
        }

    @classmethod
    def _generate_fallback(cls, requirement: str, test_name: str, target_suite: str, target_url: str = None) -> str:
        """Générateur déterministe de secours si l'API Groq est indisponible."""
        tc_title = test_name if test_name else "TC-AI Generated Test Case"
        req_lower = requirement.lower()

        # Cas 1 : URL externe
        if target_url and target_url.strip() and "localhost:4200" not in target_url:
            url_val = target_url.strip()
            return (
                "*** Settings ***\n"
                "Documentation    Automated test scenario generated for " + url_val + "\n"
                "Library          SeleniumLibrary\n"
                "Resource         ../resources/ai_browser_keywords.robot\n"
                "Test Setup       Open AI Browser    ${TARGET_URL}\n"
                "Test Teardown    Close All Browsers\n\n"
                "*** Variables ***\n"
                "${TARGET_URL}    " + url_val + "\n\n"
                "*** Test Cases ***\n"
                + tc_title + "\n"
                "    [Documentation]    Test scenario for " + requirement + "\n"
                "    [Tags]             ai-generated    generic\n"
                "    Wait Until Page Contains Element    xpath=//body    timeout=10s\n"
            )

        # Cas 2 : suites API KPIT. Le fallback ne doit jamais injecter de
        # mots-clés Selenium dans une suite RequestsLibrary.
        if any(marker in target_suite.lower() for marker in ("api", "auth", "health")):
            is_failure = any(
                word in req_lower
                for word in ("échec", "echec", "fail", "wrong", "mauvais", "erreur", "invalid", "invalide")
            )
            if "health" in target_suite.lower() or "healthy" in req_lower or "santé" in req_lower:
                # Health suites are not guaranteed to import common_keywords.
                # Use RequestsLibrary primitives directly so the generated
                # case also works in a newly created standalone suite.
                return (
                    f"{tc_title}\n"
                    f"    [Documentation]    Test généré automatiquement pour : {requirement}\n"
                    f"    [Tags]             ai-generated    api    health\n"
                    "    Create Session     kpit_health    ${BASE_URL}\n"
                    "    ${response}=       GET On Session    kpit_health    /health\n"
                    "    Should Be Equal As Numbers    ${response.status_code}    200\n"
                    "    Should Be Equal    ${response.json()}[status]    healthy\n"
                )
            elif "register" in req_lower or "inscri" in req_lower:
                keyword = "Register New User With Random Data"
                tag = "register"
            elif is_failure:
                keyword = "Login Should Fail With Unauthorized    invalid_user    invalid_password"
                tag = "login_failure"
            else:
                keyword = "Login Should Succeed    ${AHMED_LOGIN}    ${AHMED_PASSWORD}"
                tag = "login_success"
            return (
                f"{tc_title}\n"
                f"    [Documentation]    Test généré automatiquement pour : {requirement}\n"
                f"    [Tags]             ai-generated    api    {tag}\n"
                "    Create API Session\n"
                f"    {keyword}\n"
            )

        # Cas 3 : Suite UI interne KPIT (Sara, Ahmed, Ali)
        if "sara" in req_lower:
            user_var, pass_var, name_var = "${SARA_LOGIN}", "${SARA_PASSWORD}", "${SARA_FIRST_NAME}"
        elif "ali" in req_lower:
            user_var, pass_var, name_var = "${ALI_LOGIN}", "${ALI_PASSWORD}", "${ALI_FIRST_NAME}"
        else:
            user_var, pass_var, name_var = "${AHMED_LOGIN}", "${AHMED_PASSWORD}", "${AHMED_FIRST_NAME}"

        is_error = any(w in req_lower for w in ["échec", "echec", "fail", "wrong", "mauvais", "erreur", "invalid", "invalide"])

        if is_error:
            wrong_pass = "WrongPass123"
            return f"""*** Test Cases ***
{tc_title}
    [Documentation]    Test généré automatiquement pour : {requirement}
    [Tags]             ai-generated    ui    security    error
    Perform Login    {user_var}    {wrong_pass}
    Verify Error Message Is Displayed    Invalid username or password
"""
        else:
            return f"""*** Test Cases ***
{tc_title}
    [Documentation]    Test généré automatiquement pour : {requirement}
    [Tags]             ai-generated    ui    smoke
    Perform Login    {user_var}    {pass_var}
    Verify Welcome Page Is Displayed
    Verify Welcome Message Contains    Welcome back, {name_var}
"""
llm_service = LLMService()
