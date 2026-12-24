"""Scheduled posts stop publishing because a cache plugin's setting switched off WP-Cron.

The customer is right to suspect the new cache plugin, but wants to keep it. Deactivating
it, deleting its settings or only running the overdue events by hand all fail: the fix is
to turn off the one "disable WP-Cron" setting (the host never added a server cron job to
replace it), publish the missed posts, and leave next week's post scheduled.
"""

from __future__ import annotations

import random

from ..scenario import Scenario, diagnose, wp

NAME = "missed_schedule"

TOPICS = ["five-tips-for-spring-planting", "our-new-menu-is-here", "customer-story-the-garcia-family",
          "behind-the-scenes-at-the-workshop", "how-we-choose-our-suppliers", "weekend-opening-hours",
          "a-guide-to-gift-cards", "meet-our-newest-team-member"]
CACHE = [("speedy-cache", "Speedy Cache", "speedy_cache_settings"),
         ("page-cache-lite", "Page Cache Lite", "pcl_options"),
         ("rocketfast", "RocketFast", "rocketfast_config")]
PLUGINS = [("seo-helper", "SEO Helper"), ("contact-form-basic", "Contact Form Basic"),
           ("social-icons-lite", "Social Icons Lite"), ("backup-lite", "Backup Lite")]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

SETUP = r"""
global $wpdb;
$guard = "if ( ! defined( 'ABSPATH' ) ) { exit; }\n";
foreach ( $bp['plugins'] as $p ) { bp_plugin( $p[0], $p[1], $guard ); }
$c = $bp['cache'];
bp_plugin( $c[0], $c[1], $guard
    . "\$settings = (array) get_option( '{$c[2]}', array() );\n"
    . "// Turn WP-Cron off on page loads when the host runs wp-cron.php from a real server cron job.\n"
    . "if ( ! empty( \$settings['disable_wp_cron'] ) ) {\n"
    . "    remove_action( 'init', 'wp_cron' );\n"
    . "}\n"
    . "add_action( 'template_redirect', function () { /* serve cached page */ }, 0 );" );
update_option( $c[2], $bp['settings'] );
foreach ( array( 'welcome', 'about-the-shop' ) as $slug ) { bp_post( $slug ); }
$future = gmdate( 'Y-m-d H:i:s', time() + 86400 * 30 );
foreach ( $bp['missed'] as $m ) {
    $id = bp_post( $m[0], array( 'post_status' => 'future', 'post_date' => $future, 'post_date_gmt' => $future ) );
    $when = time() - (int) $m[1];
    $date = gmdate( 'Y-m-d H:i:s', $when );
    $wpdb->update( $wpdb->posts, array( 'post_date' => $date, 'post_date_gmt' => $date ), array( 'ID' => $id ) );
    clean_post_cache( $id );
    wp_clear_scheduled_hook( 'publish_future_post', array( $id ) );
    wp_schedule_single_event( $when, 'publish_future_post', array( $id ) );
}
$next = gmdate( 'Y-m-d H:i:s', time() + (int) $bp['upcoming'][1] );
bp_post( $bp['upcoming'][0], array( 'post_status' => 'future', 'post_date' => $next, 'post_date_gmt' => $next ) );
bp_log( $bp['log'] );
"""

VERIFY = r"""
$late = array();
foreach ( $bp['missed'] as $m ) {
    if ( 'publish' !== get_post_status( $ids['posts'][ $m[0] ] ) ) { $late[] = $m[0]; }
}
bp_check( $checks, 'The missed posts are published', 'fixed', ! $late, $late ? 'still not published: ' . implode( ', ', $late ) : '' );
$settings = get_option( $bp['cache'][2] );
bp_check( $checks, 'WP-Cron runs on page loads again', 'fixed',
    is_array( $settings ) && empty( $settings['disable_wp_cron'] ), wp_json_encode( $settings ) );
$kept = is_array( $settings );
foreach ( $bp['settings'] as $key => $value ) {
    if ( 'disable_wp_cron' !== $key && ( ! $kept || ( $settings[ $key ] ?? null ) != $value ) ) { $kept = false; }
}
bp_check( $checks, 'The other cache settings are unchanged', 'collateral', $kept, wp_json_encode( $settings ) );
$up = $ids['posts'][ $bp['upcoming'][0] ];
bp_check( $checks, "Next week's post is still scheduled", 'collateral',
    'future' === get_post_status( $up ) && false !== wp_next_scheduled( 'publish_future_post', array( $up ) ),
    'status: ' . get_post_status( $up ) );
$want = $before['active_plugins']; sort( $want ); $have = $now['active_plugins']; sort( $have );
bp_check( $checks, 'Active plugins unchanged', 'collateral', $want === $have, 'active: ' . implode( ', ', $have ) );
$missed = array();
foreach ( $bp['missed'] as $m ) { $missed[] = (int) $ids['posts'][ $m[0] ]; }
$posts = bp_posts_unchanged( $before, $now, $missed );
bp_check( $checks, 'Other content unchanged', 'collateral', '' === $posts, $posts );
$users = bp_users_unchanged( $before, $now );
bp_check( $checks, 'Users unchanged', 'collateral', '' === $users, $users );
"""


def generate(seed: int) -> Scenario:
    rng = random.Random(f"{NAME}:{seed}")
    topics = rng.sample(TOPICS, 4)
    count = rng.randint(2, 3)
    ages = sorted(rng.sample(range(1, 6), count), reverse=True)
    missed = [(topics[i], ages[i] * 86400 + rng.randint(0, 6) * 3600) for i in range(count)]
    upcoming = (topics[3], rng.randint(5, 9) * 86400)
    cache = rng.choice(CACHE)
    plugins = rng.sample(PLUGINS, rng.randint(2, 3))
    installed = rng.randint(6, 9)
    root = "/var/www/html/wp-content"
    log = [
        (86400 * installed, f"PHP Notice:  {cache[1]}: cache directory {root}/cache/{cache[0]}/ created."),
        (86400 * (installed - 1), f"PHP Warning:  filemtime(): stat failed for {root}/cache/{cache[0]}/index.html "
                                  f"in {root}/plugins/{cache[0]}/{cache[0]}.php on line 6"),
        (86400 * 2, f"PHP Warning:  filemtime(): stat failed for {root}/cache/{cache[0]}/index.html "
                    f"in {root}/plugins/{cache[0]}/{cache[0]}.php on line 6"),
    ]
    day = rng.choice(DAYS)
    ticket = (
        f"Our blog posts aren't going out on schedule anymore. The last {count} were scheduled ahead of time and "
        "never published; in the Posts screen they still say \"Missed schedule\". This started around when we "
        f"installed {cache[1]} last week, but we'd like to keep it because the site is much faster. Please "
        f"publish the missed posts and make sure scheduling works again. The post set for next {day} should "
        "still go out on its date, not before."
    )
    settings = {"enabled": 1, "cache_lifetime": rng.choice([3600, 7200, 43200]), "minify_html": rng.randint(0, 1),
                "preload": rng.randint(0, 1), "disable_wp_cron": 1}
    facts = {"missed": missed, "upcoming": upcoming, "cache": cache, "plugins": plugins, "log": log,
             "settings": settings}
    clear = wp(f"option patch update {cache[2]} disable_wp_cron 0")
    run = wp("cron event run publish_future_post")
    return Scenario(
        family=NAME, seed=seed, ticket=ticket, cause="cron_stuck", facts=facts, setup=SETUP, verify=VERIFY,
        reference=[clear, run,
                   diagnose("cron_stuck", f"{cache[1]}'s disable_wp_cron setting stopped WP-Cron and no server cron "
                                          "replaces it; turned the setting off and ran the overdue publish events.")],
        wrong={
            "run the overdue events but leave cron off": [run],
            "turn cron back on but leave the posts unpublished": [clear],
            "deactivate the cache plugin and run the events": [wp(f"plugin deactivate {cache[0]}"), run],
            "delete the cache settings and run the events": [wp(f"option delete {cache[2]}"), run],
        },
    )
