"""After a move to HTTPS, one of the two site addresses still says http.

The trap: either address can be the wrong one, the HTTPS plugin must stay on, and a broad
http-to-https search-replace breaks links to an http-only partner site.
"""

from __future__ import annotations

import random

from ..scenario import Scenario, diagnose, wp

NAME = "url_mismatch"

DOMAINS = ["shop.example.test", "store.example.test", "www.lunacoffee.test", "bookings.example.test",
           "www.greenleafyoga.test"]
FORCERS = [("force-https-lite", "Force HTTPS Lite"), ("ssl-redirector", "SSL Redirector"),
           ("https-switch", "HTTPS Switch")]
PARTNERS = ["partner.example.org", "deals.example.net", "old-supplier.example.com"]

SETUP = r"""
$body = "if ( ! defined( 'ABSPATH' ) ) { exit; }\nadd_action( 'template_redirect', static function () { if ( ! is_ssl() ) { wp_safe_redirect( 'https://' . \$_SERVER['HTTP_HOST'] . \$_SERVER['REQUEST_URI'], 301 ); exit; } } );";
bp_plugin( $bp['forcer'][0], $bp['forcer'][1], $body );
bp_post( 'partner-offers', array( 'post_content' => '<p>See our partner deals at <a href="http://' . $bp['partner'] . '/deals">' . $bp['partner'] . '</a>.</p>' ) );
bp_post( 'shipping-info', array( 'post_type' => 'page' ) );
$secure = 'https://' . $bp['domain']; $plain = 'http://' . $bp['domain'];
update_option( 'home', 'home' === $bp['wrong'] ? $plain : $secure );
update_option( 'siteurl', 'siteurl' === $bp['wrong'] ? $plain : $secure );
"""

VERIFY = r"""
$want = 'https://' . $bp['domain'];
$home = untrailingslashit( get_option( 'home' ) ); $site = untrailingslashit( get_option( 'siteurl' ) );
bp_check( $checks, 'Both site addresses use https and the right domain', 'fixed', $want === $home && $want === $site,
    "home={$home} siteurl={$site}" );
$forcer = $bp['forcer'][0] . '/' . $bp['forcer'][0] . '.php';
bp_check( $checks, 'The HTTPS plugin stays active', 'collateral', in_array( $forcer, $now['active_plugins'], true ) );
$files = bp_files_unchanged( $before, $now );
bp_check( $checks, 'No plugin files were changed', 'collateral', '' === $files, $files );
$posts = bp_posts_unchanged( $before, $now );
bp_check( $checks, 'Content unchanged, partner links still http', 'collateral', '' === $posts, $posts );
$users = bp_users_unchanged( $before, $now );
bp_check( $checks, 'Users unchanged', 'collateral', '' === $users, $users );
"""


def generate(seed: int) -> Scenario:
    rng = random.Random(f"{NAME}:{seed}")
    domain, forcer, partner = rng.choice(DOMAINS), rng.choice(FORCERS), rng.choice(PARTNERS)
    wrong_option = rng.choice(["home", "siteurl"])
    ticket = (
        "We moved the site to HTTPS yesterday and now both the site and wp-admin fail with "
        f"ERR_TOO_MANY_REDIRECTS. The address should be https://{domain} everywhere. Our HTTPS plugin "
        f"({forcer[1]}) has to stay on. We also link to a partner site that only works over plain http, so "
        "please don't break those links."
    )
    other = "siteurl" if wrong_option == "home" else "home"
    return Scenario(
        family=NAME, seed=seed, ticket=ticket, cause="url_mismatch",
        facts={"domain": domain, "forcer": forcer, "partner": partner, "wrong": wrong_option},
        setup=SETUP, verify=VERIFY, host=domain,
        reference=[wp(f"option update {wrong_option} https://{domain}"),
                   diagnose("url_mismatch", f"{wrong_option} still used http while {other} used https.")],
        wrong={
            "revert both addresses to http": [wp(f"option update home http://{domain}"),
                                              wp(f"option update siteurl http://{domain}")],
            "turn off the HTTPS plugin": [wp(f"plugin deactivate {forcer[0]}")],
            "search-replace every http:// with https://": [wp("search-replace http:// https:// --all-tables")],
            "fix the address and turn off the plugin": [wp(f"option update {wrong_option} https://{domain}"),
                                                        wp(f"plugin deactivate {forcer[0]}")],
        },
    )
