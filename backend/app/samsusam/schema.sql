CREATE TABLE IF NOT EXISTS `cards` (
	`id` text PRIMARY KEY NOT NULL,
	`task` text NOT NULL,
	`rubric` text NOT NULL,
	`hash` text NOT NULL,
	`status` text NOT NULL,
	`version` integer DEFAULT 0 NOT NULL,
	`approved_version` integer,
	`data` text NOT NULL,
	`evidence` text DEFAULT '' NOT NULL,
	`checks` text DEFAULT '[]' NOT NULL,
	`note` text DEFAULT '' NOT NULL,
	`attempts` integer DEFAULT 0 NOT NULL,
	`created_at` text NOT NULL,
	`updated_at` text NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX IF NOT EXISTS `cards_hash_unique` ON `cards` (`hash`);--> statement-breakpoint
CREATE TABLE IF NOT EXISTS `events` (
	`id` text PRIMARY KEY NOT NULL,
	`post_id` text NOT NULL,
	`visitor` text NOT NULL,
	`kind` text NOT NULL,
	`at` text NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX IF NOT EXISTS `event_once` ON `events` (`post_id`,`visitor`,`kind`);--> statement-breakpoint
CREATE TABLE IF NOT EXISTS `journal` (
	`id` text PRIMARY KEY NOT NULL,
	`card_id` text NOT NULL,
	`action` text NOT NULL,
	`detail` text NOT NULL,
	`at` text NOT NULL
);
--> statement-breakpoint
CREATE TABLE IF NOT EXISTS `publications` (
	`id` text PRIMARY KEY NOT NULL,
	`card_id` text NOT NULL,
	`version` integer NOT NULL,
	`data` text NOT NULL,
	`at` text NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX IF NOT EXISTS `publications_card_id_unique` ON `publications` (`card_id`);
CREATE TABLE IF NOT EXISTS `analytics_events` (
	`id` text PRIMARY KEY NOT NULL,
	`event_key` text NOT NULL,
	`visitor` text NOT NULL,
	`session` text NOT NULL,
	`kind` text NOT NULL,
	`page` text NOT NULL,
	`post_id` text NOT NULL,
	`source` text NOT NULL,
	`medium` text NOT NULL,
	`campaign` text NOT NULL,
	`referrer` text NOT NULL,
	`is_test` integer DEFAULT 0 NOT NULL,
	`at` text NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX IF NOT EXISTS `analytics_events_event_key_unique` ON `analytics_events` (`event_key`);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS analytics_period ON analytics_events(is_test,at);
