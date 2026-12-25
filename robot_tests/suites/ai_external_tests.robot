*** Settings ***
Documentation    Generated Test Suite
Library          SeleniumLibrary
Test Setup       Open Browser    ${URL}    ${BROWSER}
Test Teardown    Close Browser

*** Variables ***
${BROWSER}       chrome
${URL}           https://www.saucedemo.com
${USERNAME}      standard_user
${PASSWORD}      secret_sauce

*** Test Cases ***
