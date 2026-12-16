from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

MAX_LOAD_LBS = 150_000


class PlaceSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    label = serializers.CharField(allow_blank=True, max_length=250, default="")


class AnalyzeSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure = serializers.DateTimeField()
    load_lbs = serializers.IntegerField(min_value=0, max_value=MAX_LOAD_LBS)
    interval = serializers.ChoiceField(choices=["auto", "10", "25", "50"], default="auto")
    hos = serializers.BooleanField(default=False)

    def validate_departure(self, value):
        now = timezone.now()
        if value < now - timedelta(hours=6):
            raise serializers.ValidationError("Departure can't be more than 6 hours in the past.")
        if value > now + timedelta(days=3):
            raise serializers.ValidationError("The forecast only reaches about three days ahead. Pick an earlier departure.")
        return value