*** Settings ***
Documentation     Shared browser setup for AI-generated external Robot tests.
...               Disables Chrome password-manager / leak popups and normalizes
...               timing so generated tests behave the same alone or in a suite.
Library           SeleniumLibrary


*** Keywords ***
Open AI Browser
    [Documentation]    Opens Chrome with password-manager popups disabled.
    [Arguments]        ${url}    ${browser}=chrome
    ${options}=        Evaluate    sys.modules['selenium.webdriver'].ChromeOptions()    sys, selenium.webdriver
    Call Method        ${options}    add_argument    --disable-save-password-bubble
    Call Method        ${options}    add_argument    --disable-popup-blocking
    Call Method        ${options}    add_argument    --disable-notifications
    Call Method        ${options}    add_argument    --disable-infobars
    Call Method        ${options}    add_argument    --no-first-run
    Call Method        ${options}    add_argument    --no-default-browser-check
    Call Method        ${options}    add_argument    --disable-features\=PasswordLeakDetection,SafeBrowsing,LeakDetection
    ${prefs}=          Create Dictionary
    ...                credentials_enable_service=${False}
    ...                profile.password_manager_enabled=${False}
    ...                profile.password_manager_leak_detection=${False}
    Call Method        ${options}    add_experimental_option    prefs    ${prefs}
    Open Browser       ${url}    ${browser}    options=${options}
    Set Selenium Speed    0s
    Maximize Browser Window
