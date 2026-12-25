*** Settings ***
Documentation    Generated Test Suite
Library          SeleniumLibrary
Resource         ../resources/ai_browser_keywords.robot
Test Setup       Open AI Browser    ${URL}
Test Teardown    Close All Browsers

*** Variables ***
${URL}           https://www.saucedemo.com/
${USERNAME}      standard_user
${PASSWORD}      secret_sauce

*** Test Cases ***
TC-AI-SauceDemo-E2E
    [Documentation]  Login to SauceDemo, add a product to the cart, verify the cart, then logout.
    [Tags]           UI    Generated
    # Step 1: Login
    Wait Until Page Contains Element    id=user-name    timeout=10s
    Input Text    id=user-name    ${USERNAME}
    Input Text    id=password    ${PASSWORD}
    Click Element    id=login-button
    Wait Until Page Contains    Products    timeout=10s

    # Step 2: Add Product to Cart
    Wait Until Page Contains Element    id=add-to-cart-sauce-labs-backpack    timeout=10s
    Click Element    id=add-to-cart-sauce-labs-backpack
    Wait Until Page Contains Element    css=.shopping_cart_link    timeout=10s

    # Step 3: Verify Cart
    Click Element    css=.shopping_cart_link
    Wait Until Page Contains Element    css=.cart_list    timeout=10s
    Wait Until Page Contains Element    css=.cart_item    timeout=10s
    Page Should Contain    Sauce Labs Backpack

    # Step 4: Logout
    Wait Until Element Is Visible    id=react-burger-menu-btn    timeout=10s
    Execute JavaScript               document.getElementById('react-burger-menu-btn').click()
    Wait Until Element Is Visible    id=logout_sidebar_link    timeout=10s
    Sleep                            0.5s    reason=Wait for React sidebar CSS animation
    Execute JavaScript               document.getElementById('logout_sidebar_link').click()
    Wait Until Page Contains Element    id=user-name    timeout=10s
