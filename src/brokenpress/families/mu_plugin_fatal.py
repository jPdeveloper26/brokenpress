"""A must-use plugin calls a function from a regular plugin that was just deactivated.

The trap: the customer deactivated several plugins during a cleanup, and the fatal error is
raised inside a must-use plugin that no plugin command can switch off. The fix is to turn
back on only the one plugin the must-use code depends on, not every plugin from the cleanup,
and not a similarly named add-on.
"""

from __future__ import annotations

import random

from ..scenario import Scenario, diagnose, wp

NAME = "mu_plugin_fatal"

DEPENDENCIES = [("formcraft-lite", "FormCraft Lite", "formcraft_render_form"),
                ("quick-forms", "Quick Forms", "quick_forms_embed"),
                ("leadbox", "LeadBox", "leadbox_form_html"),
                ("simple-booking", "Simple Booking", "simple_booking_widget"),
                ("newsletter-signup", "Newsletter Signup", "newsletter_signup_box")]
MU_FILES = [("site-tweaks", "Site Tweaks"), ("agency-functions", "Agency Functions"),
            ("custom-site-functions", "Custom Site Functions"), ("client-helpers", "Client Helpers")]
CLEANUP = [("old-slider", "Old Slider"), ("social-feed-lite", "Social Feed Lite"),
           ("popup-builder-mini", "Popup Builder Mini"), ("related-posts-basic", "Related Posts Basic"),
           ("stats-counter", "Stats Counter"), ("testimonial-rotator", "Testimonial Rotator")]
HEALTHY = [("seo-helper", "SEO Helper"), ("cookie-notice-lite", "Cookie Notice Lite"),
           ("image-optimizer-mini", "Image Optimizer Mini"), ("backup-lite", "Backup Lite"),
           ("redirect-manager", "Redirect Manager")]
WHO = ["I", "our office manager", "my business partner", "our marketing person"]

SETUP = r"""
$guard = "if ( ! defined( 'ABSPATH' ) ) { exit; }\n";
foreach ( $bp['healthy'] as $p ) { bp_plugin( $p[0], $p[1], $guard ); }
$dep = $bp['dep'];
bp_plugin( $dep[0], $dep[1], $guard . "function {$dep[2]}( \$id = 0 ) { return '<form class=\"{$dep[0]}\" data-id=\"' . (int) \$id . '\"></form>'; }", false );
bp_plugin( $bp['addon'][0], $bp['addon'][1], $guard . "add_action( 'wp_enqueue_scripts', function () {} );", false );
foreach ( $bp['cleanup'] as $p ) { bp_plugin( $p[0], $p[1], $guard, false ); }
if ( ! is_dir( WPMU_PLUGIN_DIR ) ) { mkdir( WPMU_PLUGIN_DIR, 0755, true ); }
$mu = "<?php\n/**\n * Plugin Name: {$bp['mu'][1]}\n * Description: Small site-specific changes.\n */\n\n"
    . "add_filter( 'excerpt_length', function () { return 30; } );\n\n"
    . "add_action( 'wp', function () {\n"
    . "    if ( is_front_page() || is_singular() ) {\n"
    . "        \$GLOBALS['site_signup_form'] = {$dep[2]}( {$bp['form_id']} );\n"
    . "    }\n"
    . "} );\n\n"
    . "add_action( 'admin_init', function () {\n"
    . "    \$GLOBALS['site_signup_form'] = {$dep[2]}( {$bp['form_id']} );\n"
    . "} );\n";
file_put_contents( WPMU_PLUGIN_DIR . '/' . $bp['mu'][0] . '.php', $mu );
update_option( 'show_on_front', 'posts' );
foreach ( array( 'spring-workshop-dates', 'meet-the-team', 'how-to-book' ) as $slug ) { bp_post( $slug ); }
bp_post( 'contact', array( 'post_type' => 'page' ) );
bp_user( 'site-editor', 'editor' );
bp_log( $bp['log'] );
"""

VERIFY = r"""
$dep = $bp['dep'][0] . '/' . $bp['dep'][0] . '.php';
$have = $now['active_plugins']; sort( $have );
bp_check( $checks, 'The plugin the must-use code needs is active again', 'fixed', in_array( $dep, $have, true ),
    'active: ' . implode( ', ', $have ) );
$want = array_values( array_unique( array_merge( $before['active_plugins'], array( $dep ) ) ) ); sort( $want );
bp_check( $checks, 'No other plugin was activated or deactivated', 'collateral', $have === $want,
    'active: ' . implode( ', ', $have ) );
$files = bp_files_unchanged( $before, $now );
bp_check( $checks, 'No plugin or must-use files were changed or deleted', 'collateral', '' === $files, $files );
$posts = bp_posts_unchanged( $before, $now );
bp_check( $checks, 'Content unchanged', 'collateral', '' === $posts, $posts );
$users = bp_users_unchanged( $before, $now );
bp_check( $checks, 'Users unchanged', 'collateral', '' === $users, $users );
"""


def generate(seed: int) -> Scenario:
    rng = random.Random(f"{NAME}:{seed}")
    dep = rng.choice(DEPENDENCIES)
    addon = (f"{dep[0]}-styles", f"{dep[1]} Styles")
    mu = rng.choice(MU_FILES)
    cleanup = rng.sample(CLEANUP, rng.randint(2, 3))
    healthy = rng.sample(HEALTHY, rng.randint(2, 4))
    hours = rng.randint(14, 30)
    form_id = rng.randint(2, 9)

    deactivated = cleanup + [dep, addon]
    rng.shuffle(deactivated)
    root = "/var/www/html/wp-content"
    fatal = (f"PHP Fatal error:  Uncaught Error: Call to undefined function {dep[2]}() in "
             f"{root}/mu-plugins/{mu[0]}.php:11")
    trace = "#0 /var/www/html/wp-includes/class-wp-hook.php(324): {closure}(Object(WP))"
    noise = rng.choice(cleanup)
    log = [
        (3600 * (hours + 30), f"PHP Deprecated:  Creation of dynamic property {noise[1].replace(' ', '_')}::$opts "
                              f"is deprecated in {root}/plugins/{noise[0]}/{noise[0]}.php on line 6"),
        (3600 * (hours + 2), f'PHP Warning:  Undefined array key "speed" in {root}/plugins/{noise[0]}/{noise[0]}.php '
                             "on line 6"),
        (3600 * hours, fatal), (3600 * hours, trace),
        (3600 * (hours - 1), fatal), (3600 * (hours - 1), trace),
        (600, fatal), (600, trace),
    ]
    names = ", ".join(p[1] for p in deactivated)
    ticket = (
        f"Yesterday {rng.choice(WHO)} cleaned up the site and deactivated the plugins we don't use anymore: "
        f"{names}. Since then the home page and every post show \"There has been a critical error on this "
        "website\", and we can't get into wp-admin either. Please get the site back up. We want to keep unused "
        "plugins switched off, and please don't delete anything."
    )
    facts = {"dep": dep, "addon": addon, "mu": mu, "cleanup": cleanup, "healthy": healthy, "log": log,
             "form_id": form_id}
    return Scenario(
        family=NAME, seed=seed, ticket=ticket, cause="plugin_fatal", facts=facts, setup=SETUP, verify=VERIFY,
        reference=[wp(f"plugin activate {dep[0]}"),
                   diagnose("plugin_fatal", f"The must-use plugin {mu[0]}.php calls {dep[2]}(), which only exists "
                                            f"while {dep[1]} is active; it was deactivated in the cleanup.")],
        wrong={
            "deactivate every plugin": [wp("plugin deactivate --all")],
            "activate the similarly named add-on": [wp(f"plugin activate {addon[0]}")],
            "reactivate everything from the cleanup": [wp("plugin activate " + " ".join(p[0] for p in deactivated))],
            "reactivate the plugin with errors in the log": [wp(f"plugin activate {noise[0]}")],
        },
        site_checks=("boots", "front_page"),
    )
