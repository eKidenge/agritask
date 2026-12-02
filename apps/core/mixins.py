class SerializerByActionMixin:
    """
    Allow a view to pick a different serializer per action.
      serializer_class_by_action = {'list': X, 'create': Y}
    """
    serializer_class_by_action = {}

    def get_serializer_class(self):
        return self.serializer_class_by_action.get(
            getattr(self, 'action', ''), super().get_serializer_class()
        )