```robot
*** Settings ***
Documentation     Health check tests for KPIT Auth Platform API.
...               These tests verify that the API is up and responding correctly.
Library           RequestsLibrary
Library           Collections

*** Variables ***
${BASE_URL}       http://localhost:5000/api

*** Test Cases ***



TC-AI-01 health kpit
    [Documentation]    Vérifie que l'endpoint de santé de l'API KPIT est disponible et retourne un statut healthy.
    [Tags]             ai-generated    api    health
    Create Session    kpit_health    ${BASE_URL}
    ${response}=      GET On Session    kpit_health    /health
    Should Be Equal As Numbers    ${response.status_code}    200
    Should Be Equal    ${response.json()}[status]    healthy
