#include "radio_callbacks.h"

void configure_radio_window(word a, word b, RadioWindow frame)
{
    if (frame.resume == 0xd6e7) {
        radio_setup = 0x248;
        radio_start = 360;
        radio_end = 688;
    }
}

void apply_power_window(word a, word b, volatile PowerWindow frame)
{
    if (!power_profile)
        select_radio_profile(default_profile);
    set_radio_level(frame.level);
}

void set_revision_reply(word a, word b, RevisionWindow frame)
{
    VersionReply *reply = frame.reply;
    if (reply->kind == 12)
        reply->revision = get_interface_revision();
}

void adjust_radio_window(word a, word b, TrimWindow frame)
{
    typedef word (*Sample)(void);
    typedef void (*Set)(word);
    word scale;
    if (frame.resume == 0xd9ad) {
        if (!frame.busy) {
            word value = ((Sample)(radio_offset + 0xf2f2u))();
            if (!frame.setting) {
                radio_tune = (radio_tune & 0xf0ff) | 0x500;
                scale = value >= 541 ? 511 : 493;
                ((Set)(radio_offset + 0xfb02u))(3);
            } else {
                radio_tune = (radio_tune & 0xf0ff) | 0x600;
                scale = value >= 541 ? 551 : 530;
            }
            frame.scale = scale;
            ((Set)(radio_offset + 0xb35cu))(20);
        }
    } else if (frame.resume == 0xd672) {
        radio_d = 0;
        frame.mode_id = 0;
        *(volatile word *)&frame.resume = 0xd684;
    }
}

void cancel_port_timer(word a, word b, volatile TimerWindow frame)
{
    typedef void (*Cancel)(word);
    if (frame.resume == 0xce23 && port_active) {
        word index = frame.port;
        word origin = port_offset;
        TimerEntry *entry = (TimerEntry *)(0x9755u + index * 87);
        word timer = entry->timer;
        ((Cancel)(origin + 0xe019u))(timer);
        entry->timer = 0;
    }
}
