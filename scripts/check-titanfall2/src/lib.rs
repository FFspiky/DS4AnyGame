//! Development-only Respawn Squirrel parser. No game, VM or controller required.
#![cfg(test)]

use sqparse::{parse, tokenize, Flavor};

const CAMPAIGN: &str = include_str!(concat!(
    "../../../adapters/titanfall2/DS4AnyGame.Campaign/",
    "mod/scripts/vscripts/ds4ag_tf2_campaign.nut"
));

fn check(source: &str) -> Result<(), String> {
    let name = Some("ds4ag_tf2_campaign.nut");
    let tokens = tokenize(source, Flavor::SquirrelRespawn)
        .map_err(|e| e.display(source, name).to_string())?;
    parse(&tokens)
        .map_err(|e| e.display(source, &tokens, name).to_string())?;
    Ok(())
}

#[test]
fn campaign_parses_as_respawn_squirrel() {
    if let Err(message) = check(CAMPAIGN) {
        panic!("{message}");
    }
}

#[test]
fn truncated_campaign_is_rejected() {
    let broken = CAMPAIGN.trim_end().strip_suffix('}').unwrap();
    assert!(check(broken).is_err());
}
