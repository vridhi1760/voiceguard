IMAGE ?= voiceguard:latest
PY    ?= python
export PYTHONPATH := src

.PHONY: run docker-build data test local-run clean

## One command for reviewers: build the image and run everything end-to-end.
run: docker-build
	docker run --rm $(IMAGE)

docker-build:
	docker build -t $(IMAGE) .

## Steps executed inside the container (also usable locally)
data:
	$(PY) -m voiceguard generate --out data/generated

test:
	$(PY) -m pytest -q

local-run: data test
	@for s in train val test samples; do $(PY) -m voiceguard stats data/generated/$$s.jsonl; done
	$(PY) -m voiceguard eval-rules data/generated/test.jsonl

clean:
	rm -rf data/generated .pytest_cache
