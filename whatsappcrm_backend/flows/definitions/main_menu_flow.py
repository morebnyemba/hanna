# whatsappcrm_backend/flows/definitions/main_menu_flow.py

MAIN_MENU_FLOW = {
    "name": "main_menu",
    "friendly_name": "Main Menu",
    "description": "The primary navigation menu for customers, directing them to different services.",
    "trigger_keywords": ['menu', 'help', 'hi', 'hello', 'start', 'main menu', 'start over'],
    "is_active": True,
    "steps": [
        {
            "name": "ensure_customer_profile_exists",
            "is_entry_point": True,
            "type": "action",
            "config": {
                "actions_to_run": [{
                    "action_type": "update_customer_profile",
                    "fields_to_update": {}
                }]
            },
            "transitions": [
                {"to_step": "show_main_menu", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "show_main_menu",
            "type": "question",
            "config": {
                "message_config": {
                    "message_type": "interactive",
                    "interactive": {
                        "type": "list",
                        "header": {"type": "text", "text": "Pfungwa Main Menu"},
                        "body": {
                            "text": "Hello {{ contact.name | default('there') }}! I'm Hanna, your personal AI assistant for Pfungwa.\n\nHow can I help you today? Please select an option from the menu below."
                        },
                        "footer": {"text": "Session expires after 5 mins of inactivity"},
                        "action": {
                            "button": "Select an Option",
                            "sections": [
                                {
                                    "title": "Our Services",
                                    "rows": [
                                        {"id": "purchase_product", "title": "🛒 Shop Products", "description": "Solar, appliances, phones, Starlink & more."},
                                        {"id": "ai_shopping", "title": "🛍️ AI Shopping Assistant", "description": "Get AI-powered product recommendations."},
                                        {"id": "request_installation", "title": "🛠️ Request Installation", "description": "Schedule a Solar or Starlink installation."},
                                        {"id": "site_assessment", "title": "📋 Book Site Assessment", "description": "Book a site visit with our experts."},
                                        {"id": "solar_cleaning", "title": "💧 Solar Panel Cleaning", "description": "Request a cleaning service."},
                                        {"id": "apply_for_loan", "title": "💰 Apply for Loan", "description": "Apply for a cash or product loan."}
                                    ]
                                },
                                {
                                    "title": "Support & Information",
                                    "rows": [
                                        {"id": "request_warranty", "title": "🛡️ Warranty Claim", "description": "File a warranty claim for a product."},
                                        {"id": "ai_troubleshooter", "title": "🤖 AI Troubleshooter", "description": "Get instant help from our AI assistant."},
                                        {"id": "about_pfungwa", "title": "ℹ️ About Pfungwa", "description": "Learn more about our company."}
                                    ]
                                }
                            ]
                        }
                    }
                },
                "reply_config": {"expected_type": "interactive_id", "save_to_variable": "menu_choice"}
            },
            "transitions": [
                {"to_step": "show_shop_submenu", "priority": 0, "condition_config": {"type": "interactive_reply_id_equals", "value": "purchase_product"}},
                {"to_step": "start_ai_shopping_session", "priority": 1, "condition_config": {"type": "interactive_reply_id_equals", "value": "ai_shopping"}},
                {"to_step": "show_installation_submenu", "priority": 2, "condition_config": {"type": "interactive_reply_id_equals", "value": "request_installation"}},
                {"to_step": "switch_to_assessment_flow", "priority": 3, "condition_config": {"type": "interactive_reply_id_equals", "value": "site_assessment"}},
                {"to_step": "switch_to_cleaning_flow", "priority": 4, "condition_config": {"type": "interactive_reply_id_equals", "value": "solar_cleaning"}},
                {"to_step": "switch_to_loan_application_flow", "priority": 5, "condition_config": {"type": "interactive_reply_id_equals", "value": "apply_for_loan"}},
                {"to_step": "switch_to_warranty_claim_flow", "priority": 6, "condition_config": {"type": "interactive_reply_id_equals", "value": "request_warranty"}},
                {"to_step": "start_ai_troubleshooting_session", "priority": 7, "condition_config": {"type": "interactive_reply_id_equals", "value": "ai_troubleshooter"}},
                {"to_step": "show_about_pfungwa", "priority": 8, "condition_config": {"type": "interactive_reply_id_equals", "value": "about_pfungwa"}}
            ]
        },
        {
            # Max 10 rows in a WhatsApp list message (all sections combined):
            # this has 8. Add new shop sections here, not to the main menu,
            # which is already at 9.
            "name": "show_shop_submenu",
            "type": "question",
            "config": {
                "message_config": {
                    "message_type": "interactive",
                    "interactive": {
                        "type": "list",
                        "header": {"type": "text", "text": "Shop Pfungwa"},
                        "body": {"text": "What are you shopping for today? Pick a department, or open the full catalog."},
                        "footer": {"text": "Type 'menu' at any time to go back"},
                        "action": {
                            "button": "Choose Department",
                            "sections": [
                                {
                                    "title": "Departments",
                                    "rows": [
                                        {"id": "shop_all", "title": "🛒 Full Catalog", "description": "Browse every product in our catalog"},
                                        {"id": "shop_solar", "title": "☀️ Solar", "description": "Panels, batteries, inverters, kits"},
                                        {"id": "shop_appliances", "title": "🧊 Appliances", "description": "Fridges, stoves, washing machines"},
                                        {"id": "shop_phones", "title": "📱 Phones", "description": "Smartphones, tablets, accessories"},
                                        {"id": "shop_starlink", "title": "🛰️ Starlink", "description": "Kits and accessories"},
                                        {"id": "shop_furniture", "title": "🪑 Furniture", "description": "Bedroom, kitchen, fitted, luxury"},
                                        {"id": "shop_tech", "title": "💻 Tech", "description": "Computers and electronics"},
                                    ]
                                },
                                {
                                    "title": "Navigation",
                                    "rows": [
                                        {"id": "go_back_to_main_menu", "title": "🔙 Back to Main Menu", "description": "Return to main menu"}
                                    ]
                                }
                            ]
                        }
                    }
                },
                "reply_config": {"expected_type": "interactive_id", "save_to_variable": "shop_choice"}
            },
            "transitions": [
                {"to_step": "switch_to_purchase_flow", "priority": 0, "condition_config": {"type": "interactive_reply_id_equals", "value": "shop_all"}},
                {"to_step": "send_solar_products", "priority": 1, "condition_config": {"type": "interactive_reply_id_equals", "value": "shop_solar"}},
                {"to_step": "send_appliances_products", "priority": 2, "condition_config": {"type": "interactive_reply_id_equals", "value": "shop_appliances"}},
                {"to_step": "send_phones_products", "priority": 3, "condition_config": {"type": "interactive_reply_id_equals", "value": "shop_phones"}},
                {"to_step": "send_starlink_products", "priority": 4, "condition_config": {"type": "interactive_reply_id_equals", "value": "shop_starlink"}},
                {"to_step": "send_furniture_products", "priority": 5, "condition_config": {"type": "interactive_reply_id_equals", "value": "shop_furniture"}},
                {"to_step": "send_tech_products", "priority": 6, "condition_config": {"type": "interactive_reply_id_equals", "value": "shop_tech"}},
                {"to_step": "show_main_menu", "priority": 7, "condition_config": {"type": "interactive_reply_id_equals", "value": "go_back_to_main_menu"}}
            ]
        },
        {
            "name": "send_solar_products",
            "type": "action",
            "config": {
                "actions_to_run": [
                    {"action_type": "send_section_products", "params_template": {"section": "solar"}}
                ]
            },
            "transitions": [
                {"to_step": "end_after_catalog_sent", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "send_appliances_products",
            "type": "action",
            "config": {
                "actions_to_run": [
                    {"action_type": "send_section_products", "params_template": {"section": "appliances"}}
                ]
            },
            "transitions": [
                {"to_step": "end_after_catalog_sent", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "send_phones_products",
            "type": "action",
            "config": {
                "actions_to_run": [
                    {"action_type": "send_section_products", "params_template": {"section": "phones"}}
                ]
            },
            "transitions": [
                {"to_step": "end_after_catalog_sent", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "send_starlink_products",
            "type": "action",
            "config": {
                "actions_to_run": [
                    {"action_type": "send_section_products", "params_template": {"section": "starlink"}}
                ]
            },
            "transitions": [
                {"to_step": "end_after_catalog_sent", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "send_furniture_products",
            "type": "action",
            "config": {
                "actions_to_run": [
                    {"action_type": "send_section_products", "params_template": {"section": "furniture"}}
                ]
            },
            "transitions": [
                {"to_step": "end_after_catalog_sent", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "send_tech_products",
            "type": "action",
            "config": {
                "actions_to_run": [
                    {"action_type": "send_section_products", "params_template": {"section": "tech"}}
                ]
            },
            "transitions": [
                {"to_step": "end_after_catalog_sent", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "show_installation_submenu",
            "type": "question",
            "config": {
                "message_config": {
                    "message_type": "interactive",
                    "interactive": {
                        "type": "list",
                        "header": {"type": "text", "text": "Installation Services"},
                        "body": {"text": "Great! Which type of installation service do you need?"},
                        "footer": {"text": "Select an installation type"},
                        "action": {
                            "button": "Select Installation",
                            "sections": [
                                {
                                    "title": "Installation Types",
                                    "rows": [
                                        {"id": "switch_to_solar_install", "title": "☀️ Solar Installation", "description": "Solar power system setup"},
                                        {"id": "switch_to_starlink_install", "title": "🛰️ Starlink Installation", "description": "Starlink satellite internet setup"},
                                        {"id": "switch_to_hybrid_install", "title": "⚡ Hybrid Installation", "description": "Combined Starlink + Solar setup"},
                                        {"id": "switch_to_furniture_install", "title": "🪑 Custom Furniture", "description": "Furniture delivery/installation"}
                                    ]
                                },
                                {
                                    "title": "Navigation",
                                    "rows": [
                                        {"id": "go_back_to_main_menu", "title": "🔙 Back to Main Menu", "description": "Return to main menu"}
                                    ]
                                }
                            ]
                        }
                    }
                },
                "reply_config": {"expected_type": "interactive_id", "save_to_variable": "install_choice"}
            },
            "transitions": [
                {"to_step": "switch_to_solar_installation_flow", "priority": 0, "condition_config": {"type": "interactive_reply_id_equals", "value": "switch_to_solar_install"}},
                {"to_step": "switch_to_starlink_installation_flow", "priority": 1, "condition_config": {"type": "interactive_reply_id_equals", "value": "switch_to_starlink_install"}},
                {"to_step": "switch_to_hybrid_installation_flow", "priority": 2, "condition_config": {"type": "interactive_reply_id_equals", "value": "switch_to_hybrid_install"}},
                {"to_step": "switch_to_custom_furniture_installation_flow", "priority": 3, "condition_config": {"type": "interactive_reply_id_equals", "value": "switch_to_furniture_install"}},
                {"to_step": "show_main_menu", "priority": 4, "condition_config": {"type": "interactive_reply_id_equals", "value": "go_back_to_main_menu"}}
            ]
        },
        {
            "name": "start_ai_troubleshooting_session",
            "type": "action",
            "config": {
                "actions_to_run": [
                    {
                        "action_type": "update_contact_field",
                        "field_path": "conversation_mode",
                        "value_template": "ai_troubleshooting"
                    }
                ]
            },
            "transitions": [
                {"to_step": "send_ai_welcome_message", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "send_ai_welcome_message",
            "type": "send_message",
            "config": {
                "message_type": "text",
                "text": {
                    "body": "You are now connected to Hanna, our AI technical expert.\n\n"
                            "To get started, please describe the issue, including:\n"
                            "1. *Product Model*\n"
                            "   (e.g., `Solar Flex`, `Hanchu`, or `Beesman`)\n"
                            "2. *The Primary Symptom*\n"
                            "   (e.g., `Red light is flashing three times`)\n\n"
                            "You can also send a photo or video of the issue.\n\n"
                            "Type 'menu' at any time to exit this session."
                }
            },
            "transitions": [
                {"to_step": "end_flow_after_ai_handoff", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "end_flow_after_ai_handoff",
            "type": "end_flow",
            "config": {
                # No final message is needed here, as the welcome message was already sent.
                # The flow simply needs to terminate.
            },
            "transitions": []
        },
        {
            "name": "start_ai_shopping_session",
            "type": "action",
            "config": {
                "actions_to_run": [
                    {
                        "action_type": "update_contact_field",
                        "field_path": "conversation_mode",
                        "value_template": "ai_shopping"
                    }
                ]
            },
            "transitions": [
                {"to_step": "send_ai_shopping_welcome_message", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "send_ai_shopping_welcome_message",
            "type": "send_message",
            "config": {
                "message_type": "text",
                "text": {
                    "body": "🛍️ Welcome to your AI Shopping Assistant!\n\n"
                            "I'm Hanna, and I'm here to help you find the right products — solar systems, home appliances, phones and more.\n\n"
                            "*How it works:*\n"
                            "1. Tell me what you need (e.g., 'a solar system for 2 fridges and 4 lights', 'a 300L fridge' or 'a phone under $200')\n"
                            "2. I'll analyze your requirements and recommend products\n"
                            "3. You can either buy immediately or get a detailed PDF recommendation\n\n"
                            "*What can I help you with today?*\n\n"
                            "Type 'menu' at any time to return to the main menu."
                }
            },
            "transitions": [
                {"to_step": "end_flow_after_ai_shopping_handoff", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "end_flow_after_ai_shopping_handoff",
            "type": "end_flow",
            "config": {
                # Flow ends, AI shopping mode takes over
            },
            "transitions": []
        },
        {
            "name": "switch_to_purchase_flow",
            "type": "action",
            "config": {
                "actions_to_run": [
                    {
                        "action_type": "send_catalog_message",
                        "params_template": {
                            "body_text": "🛒 Pfungwa Product Catalog\n\nBrowse our products below and add items to your cart. When you're ready, tap 'View Cart' to complete your order.\n\nYou can also type 'shop' to see a text-based product list.",
                            "footer_text": "Tap on products to view details"
                        }
                    }
                ]
            },
            "transitions": [
                {"to_step": "end_after_catalog_sent", "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "end_after_catalog_sent",
            "type": "end_flow",
            "config": {
                # Catalog was sent, flow ends. User can browse and place orders through the catalog.
            },
            "transitions": []
        },
        {
            "name": "switch_to_solar_installation_flow",
            "type": "switch_flow",
            "config": {
                "target_flow_name": "solar_installation_inquiry",
                "initial_context_template": {"source_flow": "main_menu"}
            },
            "transitions": []
        },
        {
            "name": "switch_to_starlink_installation_flow",
            "type": "switch_flow",
            "config": {
                "target_flow_name": "starlink_installation_request",
                "initial_context_template": {"source_flow": "main_menu"}
            },
            "transitions": []
        },
        {
            "name": "switch_to_hybrid_installation_flow",
            "type": "switch_flow",
            "config": {
                "target_flow_name": "hybrid_installation_request",
                "initial_context_template": {"source_flow": "main_menu"}
            },
            "transitions": []
        },
        {
            "name": "switch_to_custom_furniture_installation_flow",
            "type": "switch_flow",
            "config": {
                "target_flow_name": "custom_furniture_installation_request",
                "initial_context_template": {"source_flow": "main_menu"}
            },
            "transitions": []
        },
        {
            "name": "switch_to_assessment_flow",
            "type": "switch_flow",
            "config": {
                "target_flow_name": "site_inspection_request",
                "initial_context_template": {"source_flow": "main_menu"}
            },
            "transitions": []
        },
        {
            "name": "switch_to_cleaning_flow",
            "type": "switch_flow",
            "config": {
                "target_flow_name": "solar_cleaning_request",
                "initial_context_template": {"source_flow": "main_menu"}
            },
            "transitions": []
        },
        {
            "name": "switch_to_loan_application_flow",
            "type": "switch_flow",
            "config": {
                "target_flow_name": "loan_application_flow",
                "initial_context_template": {"source_flow": "main_menu"}
            },
            "transitions": []
        },
        {
            "name": "switch_to_warranty_claim_flow",
            "type": "switch_flow",
            "config": {
                "target_flow_name": "warranty_claim_request",
                "initial_context_template": {"source_flow": "main_menu"}
            },
            "transitions": []
        },
        {
            "name": "show_coming_soon",
            "type": "send_message",
            "config": {
                "message_type": "text",
                "text": {"body": "This feature is coming soon! Please check back later. Type 'menu' to return to the main menu."}
            },
            "transitions": []
        },
        {
            "name": "show_about_pfungwa",
            "type": "send_message",
            "config": {
                "message_type": "text",
                "text": {"body": "Pfungwa is a leading provider of solar and renewable energy solutions, home appliances, phones, Starlink and custom furniture, with nationwide delivery, installation and warranty support. Type 'menu' to return to the main menu."}
            },
            "transitions": []
        }
    ]
}