def logging_config(level: str) -> dict:
	return {
		"version": 1,
		"disable_existing_loggers": False,
		"formatters": {"default": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
		"handlers": {
			"console": {
				"class": "logging.StreamHandler",
				"formatter": "default",
				"stream": "ext://sys.stdout",
			},
		},
		"root": {"level": level, "handlers": ["console"]},
	}
