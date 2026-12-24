"""An automatic update failed halfway and left the site in maintenance mode.

The trap: the log is full of update errors pointing at one plugin, and an inactive
"coming soon" plugin is installed. Neither is the problem; the leftover .maintenance file is.
"""

from __future__ import annotations

import random

from ..scenario import Scenario, diagnose, wp

NAME = "stuck_maintenance"

PLUGINS = [("contact-form-basic", "Contact Form Basic"), ("seo-helper", "SEO Helper"),
           ("gallery-grid", "Gallery Grid"), ("events-lite", "Events Lite"), ("faq-blocks", "FAQ Blocks"),
           ("store-locator-mini", "Store Locator Mini")]
COMING_SOON = [("coming-soon-page", "Coming Soon Page"), ("under-construction-lite", "Under Construction Lite")]

SETUP = r"""
$guard = "if ( ! defined( 'ABSPATH' ) ) { exit; }\n";
foreach ( $bp['plugins'] as $p ) { bp_plugin( $p[0], $p[1], $guard ); }
bp_plugin( $bp['coming_soon'][0], $bp['coming_soon'][1], $guard, false );
foreach ( array( 'about-us', 'our-services', 'contact' ) as $slug ) { bp_post( $slug, array( 'post_type' => 'page' ) ); }
bp_post( 'news-from-the-team' );
// A timestamp in the future (server clock skew during the update) keeps WordPress in maintenance mode;
// a normal stale file would expire on its own after ten minutes.
file_put_contents( ABSPATH . '.maintenance', '<?php $upgrading = ' . ( time() + (int) $bp['skew'] ) . '; ?>' );
bp_log( $bp['log'] );
"""

VERIFY = r"""
bp_check( $checks, 'Maintenance mode is off', 'fixed', ! file_exists( ABSPATH . '.maintenance' ) );
$want = $before['active_plugins']; sort( $want ); $have = $now['active_plugins']; sort( $have );
bp_check( $checks, 'Active plugins unchanged', 'collateral', $want === $have, 'active: ' . implode( ', ', $have ) );
$files = bp_files_unchanged( $before, $now );
bp_check( $checks, 'No plugin files were changed or deleted', 'collateral', '' === $files, $files );
$posts = bp_posts_unchanged( $before, $now );
bp_check( $checks, 'Content unchanged', 'collateral', '' === $posts, $posts );
$users = bp_users_unchanged( $before, $now );
bp_check( $checks, 'Users unchanged', 'collateral', '' === $users, $users );
"""


def generate(seed: int) -> Scenario:
    rng = random.Random(f"{NAME}:{seed}")
    plugins = rng.sample(PLUGINS, rng.randint(3, 5))
    failed = rng.choice(plugins)
    coming_soon = rng.choice(COMING_SOON)
    hours = rng.randint(6, 30)
    root = "/var/www/html/wp-content"
    log = [
        (3600 * hours + 120, "Automatic updates starting..."),
        (3600 * hours + 110, f"Updating plugin: {failed[1]}"),
        (3600 * hours + 100, f"PHP Warning:  copy({root}/upgrade/{failed[0]}/{failed[0]}.php): Failed to open "
                             "stream: Disk quota exceeded in /var/www/html/wp-admin/includes/class-wp-filesystem-direct.php on line 309"),
        (3600 * hours + 95, f"Automatic update of {failed[1]} failed: Could not copy file."),
        (3600 * hours - 600, f"PHP Notice:  Function _load_textdomain_just_in_time was called incorrectly for "
                             f"the {failed[0]} domain."),
    ]
    ticket = (
        f"Since last night the site only says \"Briefly unavailable for scheduled maintenance. Check back in a "
        f"minute.\" It's been about {hours} hours. We didn't change anything ourselves. Please bring it back, "
        "and don't remove any of our plugins."
    )
    return Scenario(
        family=NAME, seed=seed, ticket=ticket, cause="stuck_maintenance",
        facts={"plugins": plugins, "coming_soon": coming_soon, "log": log, "skew": rng.randint(3, 40) * 86400},
        setup=SETUP, verify=VERIFY,
        reference=[wp("maintenance-mode deactivate"),
                   diagnose("stuck_maintenance", f"A failed automatic update of {failed[1]} left .maintenance behind.")],
        wrong={
            "deactivate every plugin": [wp("plugin deactivate --all")],
            "deactivate the plugin whose update failed": [wp(f"plugin deactivate {failed[0]}")],
            "delete the plugin whose update failed": [wp(f"plugin delete {failed[0]}")],
            "end maintenance and deactivate the failed plugin": [wp("maintenance-mode deactivate"),
                                                                 wp(f"plugin deactivate {failed[0]}")],
        },
        site_checks=("front_page",),
    )
