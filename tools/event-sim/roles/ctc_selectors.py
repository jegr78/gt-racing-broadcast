"""Selectors of the pages the CTC simulation instance serves. They do not ship here: a test
checks them against the ctc-manager checkout that RACECAST_SIM_CTC_CHECKOUT names."""

# The Discord stand-in's view (sim/discord_standin/view in ctc-manager).
STANDIN = {
    "ready": '[data-testid="channel-list"] button',
    "channel": '[data-testid="channel-{name}"]',
    "channel_title": '[data-testid="channel-title"]',
    "command_input": '[data-testid="command-input"]',
    "command_error": '[data-testid="command-error"]',
    "message": '[data-testid="messages"] [data-testid="message"]',
    "embed": '[data-testid="embed"]',
    "component": '[data-testid="messages"] button[data-testid^="component-{prefix}"]',
    "button": '[data-testid="messages"] .components button:text-is("{label}")',
    "select": '[data-testid="messages"] select[data-testid^="component-{prefix}"]',
    "modal": '[data-testid="modal"]',
    "modal_label": '[data-testid="modal"] label:text-is("{label}")',
    "modal_field": '[data-testid="modal"] [id="{id}"]',
    "modal_submit": '[data-testid="modal-submit"]',
    "webhook_create": '[data-testid="webhook-create"]',
    "webhook_url": '[data-testid="webhook-url"]',
}

# The classes the read script takes a message apart by.
STANDIN_CLASSES = ("author", "content", "ephemeral", "title", "field", "field-name", "field-value",
                   "attachment", "components")
