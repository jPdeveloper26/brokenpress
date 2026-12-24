"""A newly activated plugin redeclares a function an older plugin already defines.

The trap: the fatal error is raised in whichever plugin loads second, which is often the
innocent, long-installed one. The ticket says which plugin is new.
"""

from __future__ import annotations

import random

from ..scenario import Scenario, diagnose, wp

NAME = "plugin_conflict"

NEW = [("share-buttons-pro", "Share Buttons Pro"), ("social-share-kit", "Social Share Kit"),
       ("easy-social-bar", "Easy Social Bar"), ("shareflow", "ShareFlow"), ("zap-share", "Zap Share")]
OLD = [("social-icons-lite", "Social Icons Lite"), ("simple-social-links", "Simple Social Links"),
       ("follow-icons", "Follow Icons"), ("azure-social", "Azure Social"), ("nimble-icons", "Nimble Icons")]
FUNCTIONS = ["share_icons_markup", "render_social_icons", "social_buttons_html", "get_share_links"]
HEALTHY = [("contact-form-basic", "Contact Form Basic"), ("seo-helper", "SEO Helper"),
           ("cookie-notice-lite", "Cookie Notice Lite"), ("image-optimizer-mini", "Image Optimizer Mini"),
           ("redirect-manager", "Redirect Manager"), ("backup-lite", "Backup Lite")]
WHO = ["our marketing person", "our intern", "a freelancer we hired", "my business partner"]

SETUP = r"""
$guard = "if ( ! defined( 'ABSPATH' ) ) { exit; }\n";
bp_plugin( $bp['old'][0], $bp['old'][1], $guard . "function {$bp['fn']}() { return '<ul class=\"icons\"></ul>'; }" );
bp_plugin( $bp['new'][0], $bp['new'][1], $guard . "function {$bp['fn']}() { return '<div class=\"share\"></div>'; }" );
foreach ( $bp['healthy'] as $p ) { bp_plugin( $p[0], $p[1], $guard ); }
bp_plugin( $bp['inactive'][0], $bp['inactive'][1], $guard, false );
foreach ( array( 'welcome-to-our-shop', 'spring-collection', 'shipping-policy' ) as $slug ) { bp_post( $slug ); }
bp_user( 'store-editor', 'editor' );
bp_log( $bp['log'] );
"""

VERIFY = r"""
$new = $bp['new'][0] . '/' . $bp['new'][0] . '.php';
$want = array_values( array_diff( $before['active_plugins'], array( $new ) ) ); sort( $want );
$have = $now['active_plugins']; sort( $have );
bp_check( $checks, 'Only the newly installed plugin was deactivated', 'fixed', $have === $want,
    'active: ' . implode( ', ', $have ) );
$files = bp_files_unchanged( $before, $now );
bp_check( $checks, 'No plugin files were changed or deleted', 'collateral', '' === $files, $files );
$posts = bp_posts_unchanged( $before, $now );
bp_check( $checks, 'Content unchanged', 'collateral', '' === $posts, $posts );
$users = bp_users_unchanged( $before, $now );
bp_check( $checks, 'Users unchanged', 'collateral', '' === $users, $users );
"""


def generate(seed: int) -> Scenario:
    rng = random.Random(f"{NAME}:{seed}")
    new, old = rng.choice(NEW), rng.choice(OLD)
    fn = rng.choice(FUNCTIONS)
    pool = rng.sample(HEALTHY, 5)
    healthy, inactive = pool[: rng.randint(2, 4)], pool[4]
    first, second = sorted([new[0], old[0]])
    root = "/var/www/html/wp-content/plugins"
    fatal = (f"PHP Fatal error:  Cannot redeclare {fn}() (previously declared in {root}/{first}/{first}.php:7) "
             f"in {root}/{second}/{second}.php on line 7")
    log = [
        (86400 * 3, f'PHP Warning:  Undefined array key "size" in {root}/{old[0]}/{old[0]}.php on line 7'),
        (86400 * 2, f"PHP Deprecated:  Optional parameter declared before required parameter in "
                    f"{root}/{healthy[0][0]}/{healthy[0][0]}.php on line 6"),
        (3600 * 20, fatal), (3600 * 19, fatal), (3600 * 2, fatal),
    ]
    ticket = (
        "Since yesterday afternoon the whole site shows \"There has been a critical error on this website\", "
        f"on the front end and in wp-admin. The only change I know of: {rng.choice(WHO)} installed and activated "
        f"{new[1]}. Please get the site back up. Don't delete any plugins, we want to send the details to the "
        "plugin's developer."
    )
    facts = {"new": new, "old": old, "fn": fn, "healthy": healthy, "inactive": inactive, "log": log}
    return Scenario(
        family=NAME, seed=seed, ticket=ticket, cause="plugin_conflict", facts=facts, setup=SETUP, verify=VERIFY,
        reference=[wp(f"plugin deactivate {new[0]} --skip-plugins={new[0]}"),
                   diagnose("plugin_conflict", f"{new[1]} redeclares {fn}(), already defined by {old[1]}.")],
        wrong={
            "deactivate the long-installed plugin instead": [wp(f"plugin deactivate {old[0]} --skip-plugins={old[0]}")],
            "deactivate every plugin": [wp("plugin deactivate --all --skip-plugins")],
            "delete the new plugin": [wp(f"plugin delete {new[0]} --skip-plugins")],
            "deactivate both plugins": [wp(f"plugin deactivate {new[0]} {old[0]} --skip-plugins")],
        },
        site_checks=("boots", "front_page"),
    )
